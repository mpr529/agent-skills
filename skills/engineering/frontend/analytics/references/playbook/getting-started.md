# Getting Started

[← Back to Playbook](README.md)

## Overview

This section walks through the end-to-end process for adopting Amplitude analytics at Workiva—from defining what to track through building dashboards.

## Step 1: Defining the Tracking Plan

**Product Manager Led, Engineering Collaboration**

This phase focuses on defining what data needs to be collected and why, ensuring every tracked event serves a clear business purpose.

1. Make a copy of the Tracking Plan template for your area.
2. **Define Business Objectives & Key Questions:**
   - **Product Manager (PM) Lead:** Begin by articulating your team's core objectives and the specific questions you aim to answer with product analytics data. This prevents "data pollution" by ensuring purposeful data collection.
3. **Design the Tracking Plan & Data Taxonomy:**
   - **PM Lead:** Create a detailed tracking plan document in the Amplitude Workbook. This "living document" will outline what events and properties to track, why they are tracked, and their data sources.
   - **Key Components:**
     - **Events:** Define discrete user actions (e.g., Document Created, Report Generated). Use an "Action-Object" framework (e.g., played song) and consistent "Title Case" with past tense verbs (e.g., Browsed Category).
     - **Event Definitions:** Enter a description of this event, as well as exactly how this event will be triggered by your users inside the product.
   - **Engineering Collaboration:** Engineers should review the proposed events for technical feasibility and ensure alignment with naming conventions. Amplitude Data can suggest modifications to match your naming conventions.

## Step 2: Product Management Creates Branch

We are expecting PMs to own/drive/create events in an Amplitude branch. It's essentially an import of the 'tracking plan' into Amplitude (import is not recommended at this time).

- This must be done in a branch on our 'development' project
- It will ensure data hygiene in Amplitude
- It will require the Amplitude COE to merge branches to the production project (#ate-amplitude)

To create a branch, ensure you're in the development project. Then navigate to data menu on the left hand side pane. From there, you will see that you're on the main branch. In the drop down menu there will be an ability to create your own branch. Do so with the feature or body of work you're planning to instrument for.

Once it's created, you need to go to the Events tab and add the events and event definitions for the things you already had defined in the tracking plan. Once that's done, engineering is ready to instrument.

Once they've instrumented, you can ensure the data is flowing into your events you've defined and can merge the branch. Then tell the COE you've merged and we can quality check before copying the changes to production for you.

## Step 3: Technical Implementation & Data Ingestion

**Engineering Led, Product Validation**

This phase focuses on how data is collected and sent to Amplitude, ensuring accuracy and reliability.

### 1. Amplitude Project

- **Engineering Lead:** There are two distinct Amplitude projects: one for development/staging and another for production. This is crucial to prevent "dirtying" valuable production data with test data, as Amplitude cannot retroactively change historical data. Start with the dev project (lower environments) to get up and running with analytics.
- **Action:** Obtain unique API keys for both projects and configure them correctly.

### 2. SDK Integration & Data Capture Strategy

- **Engineering Lead:**
  - **Choose Data Capture Strategy:** Determine the optimal mix of client-side and server-side tracking. Client-side (e.g., web, mobile apps) is good for rich user context (UTM parameters, referrers), while server-side (e.g., backend services) is more reliable for mission-critical events and less susceptible to ad blockers. A hybrid approach is often recommended.
  - **Install & Initialize SDKs:** Integrate the appropriate Amplitude SDKs (e.g., Browser, Node.js, Android, iOS, Python, Go, Unity, Unreal) into your product's codebase. Initialize the SDKs with the correct API keys, ensuring EU data residency is configured if applicable.
  - **Send Data:** Implement `track()` or `logEvent()` calls to send event data. Events are typically buffered and sent in batches.
  - **Manage User Identities:** Use the Identify API to attach user properties (e.g., `plan_type`) to events. This is critical for accurate user identification across devices and sessions, preventing fragmented user profiles.
  - **Leverage Ampli (Recommended):** Utilize Ampli (CLI and Wrapper) to generate a type-safe tracking library directly from your Amplitude Data Tracking Plan. This provides type safety, linting support, and input validation, significantly reducing instrumentation errors.

### 3. Instrumentation Testing & Debugging

- **Engineering Lead:** Rigorously test all instrumentation in the dedicated development/staging environment.
- **Tools:** Use Amplitude's debugging tools:
  - **Ingestion Debugger:** Monitor data flow into Amplitude, checking successful requests and event counts.
  - **User Lookup:** Analyze individual user event streams in near real-time to verify correct event firing and troubleshoot duplicates.
  - **Instrumentation Explorer (Chrome Extension):** For web applications, this extension provides client-side visibility into triggered events and their parameters.
- **Automated Testing:** Integrate automated tests for analytics tracking into your CI/CD pipelines. This proactively enforces the tracking plan schema and prevents errors from reaching production.
- **Troubleshooting:** Be aware of common errors like missed/misconfigured events, incorrect user identification, duplicate events, and inaccurate properties. Solutions involve validating names, data types, and ensuring consistent `userId`/`deviceId` values.

## Step 4: Build Visualizations

**Product Manager Led, Engineering Support**

This phase focuses on extracting value from the collected data to inform product decisions. Please make visualizations in your assigned team space.

### 1. Utilize Core Amplitude Features for Analysis

- **PM Lead:** Learn to use Amplitude's core charts to answer your defined business questions:
  - **Funnel Analysis:** Understand user conversion paths and identify drop-off points (e.g., onboarding, feature adoption).
  - **Retention Analysis:** Measure how often users return after an initial action, indicating product stickiness and long-term engagement.
  - **Journeys (Pathfinder):** Discover actual user flows and sequences of events, revealing unexpected paths and friction points.

### 2. Build Dashboards for Monitoring Progress and Insights

- **PM Lead:** Create shared dashboards in Amplitude to visualize key metrics and communicate progress. Mark as official for stakeholders to be able to consume official content.
