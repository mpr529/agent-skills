# Glossary

[← Back to Playbook](../README.md)

## Application

An application is the thing that runs. It's the entry point, the final product that users interact with or that executes a task. It pulls everything together—code, configuration, libraries—and controls what happens.

- Controls the runtime
- Has a `main()` or similar entry point
- Decides what libraries to use and how to configure them
- Runs servers, handles requests, renders UIs, etc.
- Hosts Microfrontends

**Examples:**

- Wdesk's `main.dart` entrypoint
- An individual Microservice

## Library

A library is reusable code that provides specific functionality, but does not run on its own. It is called by applications (or other libraries). It has no control over how it's used—it just exposes functions, classes, or components.

- No main function
- Doesn't decide how it's used or where it's deployed
- Focuses on doing one thing well (e.g., logging, math, analytics)

**Examples:**

- The Analytics library
- Unify

## Package

*(Definition not provided in source document.)*
