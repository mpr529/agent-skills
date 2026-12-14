# billing-client

Generated Go client for the billing API.

## Regenerating the client

```sh
make generate
```

`make generate` runs `./generate.sh`, which runs the public
`openapitools/openapi-generator-cli` image against `api/openapi.yaml`.

## Docker on Cursor Cloud Agents

`.cursor/environment.json` runs `.cursor/docker-up.sh` before `./generate.sh`.
The helper installs Docker if it is missing and starts the daemon.
