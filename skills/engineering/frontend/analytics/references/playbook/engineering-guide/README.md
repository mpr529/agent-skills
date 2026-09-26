# Engineering Guide

[← Back to Playbook](../README.md)

This section is your go-to reference for adopting Analytics in your codebase, ensuring high-quality instrumentation, and supporting sustainable analytic practices across the development lifecycle.

This section supports engineers who are instrumenting analytics in either applications or libraries. The key responsibilities and best practices differ depending on what you're building—this guide covers both.

For support with this guide and all things Analytics, please join the **#support-analytics** Slack channel.

## Implementation Checklist

Start here when you're adding Analytics tracking to a new or existing codebase.

### Before You Start

- ✅ Ensure your use-case aligns with the criteria in "Is Your team Pilot-Ready?"
- ✅ Review the event naming taxonomy and property standards from the [Governance and Taxonomy](../governance-and-taxonomy.md) section
- ✅ Review the prohibited data categories and permitted data types in the [Data Collection Guidelines](../data-collection-guidelines.md) section
- ✅ Ensure that you or your team have identified the critical user flows and business questions you aim to answer with analytics
- ✅ Familiarize yourself with the Analytics SDK documentation

> **Advisory:** The "Engineering guide" in the Amplitude playbook may occasionally lag behind current guidance. The source of truth is the Golden Path Tutorial: Enabling Analytics.

## Choose Your Implementation Path

| If you are implementing analytics in... | See |
| --- | --- |
| A web library, package, or Microfrontend | [Web Library Authors](web-library-authors.md) |
| A web application like Wdesk or Carbon | [Web Application Authors](web-application-authors.md) |
| A mobile application | [Mobile Authors](mobile-authors.md) |
| A microservice like FormsService | [Microservice Authors](microservice-authors.md) |
