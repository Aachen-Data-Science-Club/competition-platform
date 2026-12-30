#!/bin/bash
set -e

echo "Starting backend entrypoint..."

# Ensure data directory exists
mkdir -p /app/data

# Only seed in development when explicitly enabled
if [ "$ENVIRONMENT" != "production" ] && [ "$RUN_SEED" = "true" ]; then
    echo "Checking database and seeding if necessary..."
    python -m seed
else
    echo "Skipping database seeding."
fi

# Execute the main command (from Dockerfile CMD)
echo "Starting the application..."
exec "$@"
