# Stop and remove old containers
sudo docker rm kuzu kuzu-explorer 2>/dev/null || true

# Create the data directory (if not already)
mkdir -p "$HOME/.kuzudb"

# For development, make it world-writable (simplest fix)
sudo chmod 777 "$HOME/.kuzudb"

# Starting the kuzu api server

export KUZU_DB_DIR="$HOME/.kuzudb"
export KUZU_PORT=8123

sudo docker run -d --name kuzu \
  -p ${KUZU_PORT}:8000 \
  -v ${KUZU_DB_DIR}:/database \
  kuzudb/api-server:latest

# Chekcing logs 

sudo docker ps | grep kuzu
sudo docker logs kuzu

curl -v http://localhost:8123/


# Starting the Kuzu-explorer UI

sudo docker stop kuzu
sudo docker rm kuzu

export KUZU_DB_DIR="$HOME/.kuzudb"
export KUZU_EXPLORER_PORT=8124

sudo docker run -d --name kuzu-explorer \
  -p ${KUZU_EXPLORER_PORT}:8000 \
  -v ${KUZU_DB_DIR}:/database \
  -e MODE=READ_ONLY \
  kuzudb/explorer:latest

http://localhost:8124/

# Switching back to pai server

sudo docker stop kuzu-explorer
sudo docker rm kuzu-explorer

export KUZU_DB_DIR="$HOME/.kuzudb"
export KUZU_PORT=8123

sudo docker run -d --name kuzu \
  -p ${KUZU_PORT}:8000 \
  -v ${KUZU_DB_DIR}:/database \
  kuzudb/api-server:latest