#!/bin/bash
# Azure Container Instances Deployment Script
# Deploys Claude Agent with Telegram to Azure

set -e

# Configuration - modify these for your deployment
RESOURCE_GROUP="${RESOURCE_GROUP:-claude-agent-rg}"
LOCATION="${LOCATION:-eastus}"
STORAGE_ACCOUNT="${STORAGE_ACCOUNT:-claudeagentstorage}"
CONTAINER_GROUP="${CONTAINER_GROUP:-claude-agent}"
ACR_NAME="${ACR_NAME:-claudeagentacr}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo_info() { echo -e "${GREEN}[INFO]${NC} $1"; }
echo_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
echo_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Check prerequisites
check_prerequisites() {
    echo_info "Checking prerequisites..."

    if ! command -v az &> /dev/null; then
        echo_error "Azure CLI (az) is not installed. Install from: https://docs.microsoft.com/en-us/cli/azure/install-azure-cli"
        exit 1
    fi

    if ! command -v docker &> /dev/null; then
        echo_error "Docker is not installed."
        exit 1
    fi

    # Check if logged into Azure
    if ! az account show &> /dev/null; then
        echo_warn "Not logged into Azure. Running 'az login'..."
        az login
    fi

    # Check for .env file
    if [ ! -f "../.env" ]; then
        echo_error ".env file not found. Copy .env.example to .env and fill in your values."
        exit 1
    fi

    echo_info "Prerequisites OK"
}

# Load environment variables
load_env() {
    echo_info "Loading environment variables..."
    set -a
    source ../.env
    set +a

    # Validate required variables
    if [ -z "$ANTHROPIC_API_KEY" ]; then
        echo_error "ANTHROPIC_API_KEY is not set in .env"
        exit 1
    fi
    if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
        echo_error "TELEGRAM_BOT_TOKEN is not set in .env"
        exit 1
    fi
    if [ -z "$TELEGRAM_AUTH_PASSWORD" ]; then
        echo_error "TELEGRAM_AUTH_PASSWORD is not set in .env"
        exit 1
    fi
}

# Create Azure resources
create_resources() {
    echo_info "Creating Azure resources..."

    # Create resource group
    echo_info "Creating resource group: $RESOURCE_GROUP"
    az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output none

    # Create storage account for file shares
    echo_info "Creating storage account: $STORAGE_ACCOUNT"
    az storage account create \
        --name "$STORAGE_ACCOUNT" \
        --resource-group "$RESOURCE_GROUP" \
        --location "$LOCATION" \
        --sku Standard_LRS \
        --output none

    # Get storage account key
    STORAGE_KEY=$(az storage account keys list \
        --resource-group "$RESOURCE_GROUP" \
        --account-name "$STORAGE_ACCOUNT" \
        --query '[0].value' -o tsv)

    # Create file shares
    echo_info "Creating file shares..."
    az storage share create --name workspace --account-name "$STORAGE_ACCOUNT" --account-key "$STORAGE_KEY" --output none
    az storage share create --name ssh-keys --account-name "$STORAGE_ACCOUNT" --account-key "$STORAGE_KEY" --output none
    az storage share create --name claude-config --account-name "$STORAGE_ACCOUNT" --account-key "$STORAGE_KEY" --output none

    # Create container registry
    echo_info "Creating container registry: $ACR_NAME"
    az acr create \
        --resource-group "$RESOURCE_GROUP" \
        --name "$ACR_NAME" \
        --sku Basic \
        --admin-enabled true \
        --output none

    echo_info "Azure resources created successfully"
}

# Build and push Docker images
build_and_push() {
    echo_info "Building and pushing Docker images..."

    # Get ACR credentials
    ACR_SERVER=$(az acr show --name "$ACR_NAME" --query loginServer -o tsv)
    ACR_USERNAME=$(az acr credential show --name "$ACR_NAME" --query username -o tsv)
    ACR_PASSWORD=$(az acr credential show --name "$ACR_NAME" --query passwords[0].value -o tsv)

    # Login to ACR
    docker login "$ACR_SERVER" -u "$ACR_USERNAME" -p "$ACR_PASSWORD"

    # Build and push agent image
    echo_info "Building agent image..."
    docker build -t "$ACR_SERVER/claude-agent:latest" ../agent/
    docker push "$ACR_SERVER/claude-agent:latest"

    # Build and push sandbox image
    echo_info "Building sandbox image..."
    docker build -t "$ACR_SERVER/claude-sandbox:latest" ../sandbox/
    docker push "$ACR_SERVER/claude-sandbox:latest"

    echo_info "Images pushed to ACR"
}

# Deploy container group
deploy_containers() {
    echo_info "Deploying container group..."

    # Get credentials
    ACR_SERVER=$(az acr show --name "$ACR_NAME" --query loginServer -o tsv)
    ACR_USERNAME=$(az acr credential show --name "$ACR_NAME" --query username -o tsv)
    ACR_PASSWORD=$(az acr credential show --name "$ACR_NAME" --query passwords[0].value -o tsv)
    STORAGE_KEY=$(az storage account keys list \
        --resource-group "$RESOURCE_GROUP" \
        --account-name "$STORAGE_ACCOUNT" \
        --query '[0].value' -o tsv)

    # Generate YAML from template
    cat > container-group-generated.yaml << EOF
apiVersion: '2021-10-01'
name: $CONTAINER_GROUP
location: $LOCATION
type: Microsoft.ContainerInstance/containerGroups
properties:
  osType: Linux
  restartPolicy: Always
  imageRegistryCredentials:
    - server: $ACR_SERVER
      username: $ACR_USERNAME
      password: $ACR_PASSWORD
  volumes:
    - name: workspace
      azureFile:
        shareName: workspace
        storageAccountName: $STORAGE_ACCOUNT
        storageAccountKey: $STORAGE_KEY
    - name: ssh-keys
      azureFile:
        shareName: ssh-keys
        storageAccountName: $STORAGE_ACCOUNT
        storageAccountKey: $STORAGE_KEY
    - name: claude-config
      azureFile:
        shareName: claude-config
        storageAccountName: $STORAGE_ACCOUNT
        storageAccountKey: $STORAGE_KEY
  containers:
    - name: sandbox
      properties:
        image: $ACR_SERVER/claude-sandbox:latest
        resources:
          requests:
            cpu: 2.0
            # Whisper large-v3 (int8) needs ~3GB while transcribing,
            # on top of Playwright/Docker overhead
            memoryInGb: 8.0
        ports:
          - port: 22
          - port: 3000
          - port: 5000
          - port: 8080
        volumeMounts:
          - name: workspace
            mountPath: /workspace
          - name: ssh-keys
            mountPath: /home/developer/.ssh
        environmentVariables:
          - name: GITHUB_TOKEN
            secureValue: '${GITHUB_TOKEN:-}'
    - name: agent
      properties:
        image: $ACR_SERVER/claude-agent:latest
        resources:
          requests:
            cpu: 1.0
            memoryInGb: 2.0
        # Web UI port. NOTE: this container group has no public ipAddress
        # configured, so the web UI is not reachable from the internet by
        # default. To expose it, add an ipAddress section to the group —
        # and put TLS in front of it, since logins are password-only.
        ports:
          - port: 8090
        volumeMounts:
          - name: workspace
            mountPath: /workspace
          - name: ssh-keys
            mountPath: /home/node/.ssh
          - name: claude-config
            mountPath: /home/node/.claude
        environmentVariables:
          - name: ANTHROPIC_API_KEY
            secureValue: '$ANTHROPIC_API_KEY'
          - name: TELEGRAM_BOT_TOKEN
            secureValue: '$TELEGRAM_BOT_TOKEN'
          - name: TELEGRAM_AUTH_PASSWORD
            secureValue: '$TELEGRAM_AUTH_PASSWORD'
          - name: GITHUB_TOKEN
            secureValue: '${GITHUB_TOKEN:-}'
          - name: SANDBOX_HOST
            value: localhost
          - name: WORKSPACE_PATH
            value: /workspace
EOF

    # Deploy
    az container create \
        --resource-group "$RESOURCE_GROUP" \
        --file container-group-generated.yaml \
        --output none

    echo_info "Container group deployed"

    # Clean up generated file
    rm container-group-generated.yaml
}

# Show status
show_status() {
    echo_info "Deployment complete!"
    echo ""
    echo "=== Container Status ==="
    az container show \
        --resource-group "$RESOURCE_GROUP" \
        --name "$CONTAINER_GROUP" \
        --query "{State:instanceView.state, IP:ipAddress.ip}" \
        -o table

    echo ""
    echo "=== Next Steps ==="
    echo "1. Open Telegram and start chatting with your bot"
    echo "2. Send /auth <your-password> to authenticate"
    echo "3. Send /claude <message> to start using Claude"
    echo ""
    echo "=== Useful Commands ==="
    echo "View logs:  az container logs -g $RESOURCE_GROUP -n $CONTAINER_GROUP --container-name agent"
    echo "Restart:    az container restart -g $RESOURCE_GROUP -n $CONTAINER_GROUP"
    echo "Stop:       az container stop -g $RESOURCE_GROUP -n $CONTAINER_GROUP"
    echo "Delete:     az container delete -g $RESOURCE_GROUP -n $CONTAINER_GROUP -y"
}

# Main
main() {
    cd "$(dirname "$0")"

    case "${1:-deploy}" in
        deploy)
            check_prerequisites
            load_env
            create_resources
            build_and_push
            deploy_containers
            show_status
            ;;
        build)
            check_prerequisites
            load_env
            build_and_push
            ;;
        status)
            az container show \
                --resource-group "$RESOURCE_GROUP" \
                --name "$CONTAINER_GROUP" \
                --query "{State:instanceView.state, IP:ipAddress.ip, Containers:containers[].{Name:name, State:instanceView.currentState.state}}" \
                -o table
            ;;
        logs)
            CONTAINER="${2:-agent}"
            az container logs \
                --resource-group "$RESOURCE_GROUP" \
                --name "$CONTAINER_GROUP" \
                --container-name "$CONTAINER" \
                --follow
            ;;
        restart)
            az container restart \
                --resource-group "$RESOURCE_GROUP" \
                --name "$CONTAINER_GROUP"
            ;;
        delete)
            echo_warn "This will delete all resources in $RESOURCE_GROUP"
            read -p "Are you sure? (y/N) " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                az group delete --name "$RESOURCE_GROUP" --yes --no-wait
                echo_info "Deletion initiated"
            fi
            ;;
        *)
            echo "Usage: $0 {deploy|build|status|logs|restart|delete}"
            echo ""
            echo "Commands:"
            echo "  deploy   - Full deployment (default)"
            echo "  build    - Build and push images only"
            echo "  status   - Show container status"
            echo "  logs     - Stream logs (optional: logs agent|sandbox)"
            echo "  restart  - Restart containers"
            echo "  delete   - Delete all resources"
            exit 1
            ;;
    esac
}

main "$@"
