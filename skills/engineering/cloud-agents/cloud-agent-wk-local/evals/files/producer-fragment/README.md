# iam-service

IAM service.

## Integration with wk-local

`.wk-local/docker-compose.yml` is the compose fragment wk-local packs for this
service. To exercise the service inside a full stack, run from a sibling
wk-local checkout:

```sh
make wk-local-backend WK_LOCAL_DIR=../wk-local
```

Unit tests: `make test`.
