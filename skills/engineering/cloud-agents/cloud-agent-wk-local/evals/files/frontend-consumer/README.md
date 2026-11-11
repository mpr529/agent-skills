# admin-portal

Admin microfrontend.

## Running against a local backend

The portal calls backend services (iam, skaardb) that run in wk-local.

1. Start the backend stack: `wk-local up -p=slimfast -f=admin`
2. Start the app: `pnpm start`
3. Open http://localhost:8080/?mockAuth=true

Unit tests mock the backend and do not need the stack: `pnpm test`.
