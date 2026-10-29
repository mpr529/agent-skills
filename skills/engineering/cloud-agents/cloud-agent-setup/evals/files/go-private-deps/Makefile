.PHONY: deps build test

deps:
	go install github.com/Workiva/parsimony@latest
	go mod download

build: deps
	go build ./...

test: deps
	go test ./...
