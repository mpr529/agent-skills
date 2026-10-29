---
name: workiva-api-design-system
description: Fetches the Workiva API Design System pages from Confluence to use as an authoritative reference when answering API design questions. Use when the user asks about API resource modeling, URL structure, sub-resources, async operations, pagination, HTTP methods, REST patterns, or any question about how Workiva APIs should be designed or structured.
metadata:
  owner: yuanwang-wf
  version: "1.0.0"
---

# Workiva API Design System Reference

When answering API design questions, fetch the relevant page(s) below using the Confluence MCP and its `confluence_batch_get_pages` tool with `expand: "body.storage"` before responding. That server is commonly `user-atlassian`, but MCP ids come from each developer's own config, so discover yours with `GetMcpTools` rather than assuming it.

## Page Index

All pages live in the **SAP** ("API Platform") Confluence space.

### API Standards (`236356349`)

| Page | Confluence ID | Use When |
|---|---|---|
| API Standards (index) | `236356349` | General starting point; links to all sub-pages |
| URLs and Query Parameters | `238519654` | Questions about URL structure, naming, query params |
| Working with Resources | `238519434` | Questions about CRUD operations, response codes |
| Resources of Intent | `238518959` | Questions about ROIs, non-CRUD actions |
| Batch Resources of Intent | `377096093` | Questions about batch operations |
| Common Domain Models | `238518656` | Questions about shared/reusable models across APIs |
| Response Formats | `238518649` | Questions about response payload structure, naming conventions |
| Long Running Operations | `238519188` | Questions about long-running or async command patterns |
| Platform API Identifiers | `164791281` | Questions about resource ID formats and conventions |
| Miscellaneous | `436379498` | Questions about date formats and other misc standards |
| Golden Path Mediation | `436383182` | Questions about gateway mediation, public URL transformation |
| Design Consultation Checklist | `342918737` | General API review or pre-ship design checks |

### Style Guides (`339903169`)

| Page | Confluence ID | Use When |
|---|---|---|
| Style Guides (index) | `339903169` | General starting point for implementation style guides |
| Filtering | `350653678` | Questions about $filter syntax, filter operators, collection filtering |
| JSON Patch | `339903177` | Questions about PATCH implementation, JSON Patch format |
| API Pagination | `350650675` | Questions about paginating collections, cursors, $maxpagesize |
| Sub-resources | `355641604` | Questions about resource hierarchy, parent/child relationships, nesting |
| Expand | `359662819` | Questions about $expand query parameter, optional field inclusion |
| Asynchronous Operations | `347768995` | Questions about async APIs, long-running operations |
| Progressively Enhancing your REST API Errors | `347767230` | Questions about error responses, HTTP status codes, error detail |
| HTTP Method Semantics | `350652090` | Questions about GET vs POST vs PATCH vs PUT vs DELETE |
| Batch Resources of Intent (Batch ROIs) | `377096100` | Questions about batch ROI implementation patterns |
| Resources of Intent (ROIs) | `359662339` | Questions about ROI implementation patterns |

## Workflow

1. Identify which page(s) are relevant to the question (use the table above).
2. Fetch those page(s) with `confluence_batch_get_pages`.
3. Use the fetched content as the authoritative source when forming your answer.
4. If the question spans multiple topics, fetch multiple pages in a single batch call.
5. Cite the specific design system guidance in your response so the user knows it's grounded in Workiva standards.

## Tips

- Some pages appear under both **API Standards** and **Style Guides** (e.g., API Pagination, Sub-resources, Asynchronous Operations, HTTP Method Semantics). The API Standards versions tend to be higher-level guidance; the Style Guides versions are implementation-focused. Fetch both when the question spans design and implementation.
- For resource modeling questions (e.g., "where should this resource live?"), always start with **Sub-resources** (`355641604`).
- For "should this be async?" questions, fetch **Asynchronous Operations** (`347768995`).
- For URL design debates, fetch **URLs and Query Parameters** (`238519654`).
- For error handling questions, fetch **Progressively Enhancing your REST API Errors** (`347767230`) and **Response Formats** (`238518649`).
- For filtering/sorting questions, fetch **Filtering** (`350653678`) and **URLs and Query Parameters** (`238519654`).
- For questions about PATCH, fetch **JSON Patch** (`339903177`) and **HTTP Method Semantics** (`350652090`).
- For questions about gateway behavior or public URLs, fetch **Golden Path Mediation** (`436383182`).
- If the question is broad or unclear, fetch **API Standards** (`236356349`) or **Style Guides** (`339903169`) to get the index and identify which child page to drill into.
