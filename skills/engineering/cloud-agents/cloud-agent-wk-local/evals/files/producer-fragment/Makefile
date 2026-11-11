.PHONY: test wk-local-backend

test:
	go test ./...

wk-local-backend:
	cd $(WK_LOCAL_DIR) && ./launch_local.sh -profile=empty -f admin
