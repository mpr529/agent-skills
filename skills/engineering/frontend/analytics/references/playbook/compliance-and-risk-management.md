# Compliance and Risk Management

[← Back to Playbook](README.md)

A strong analytics practice doesn't just drive insight—it must also uphold our responsibilities around legal compliance, data security, and responsible software development. This section outlines the standards and checkpoints required to ensure Amplitude usage aligns with Workiva's regulatory and internal obligations.

## Legal & Regulatory Compliance

**PII Handling:** Clear guidelines on what constitutes Personally Identifiable Information and how to avoid capturing it.

## Security Requirements

**SDK Hardening:** Secure implementation guidelines, including mitigation of data leaks via plugins or DOM scraping.

- **Access Controls:** Role-based permissions for Amplitude usage to ensure least-privilege access to sensitive dashboards or data.
- **Audit Logging:** Ensuring all data configuration changes are traceable and logged in alignment with InfoSec practices.

## SDLC Integration

- **Pre-Release Analytics Reviews:** Analytics instrumentation must be part of design and code reviews.
- **Automated Validation:** Linting or CI checks to detect banned patterns (e.g., unsafe event property names).
- **Documentation & Approvals:** Required documentation for newly added events, including justification, ownership, and expected usage.

## Incident Response & Escalation

- **Data Breach Protocols:** Steps to follow if sensitive data is accidentally sent to Amplitude.
- **Redaction & Cleanup Procedures:** How to request deletion or obfuscation of improperly sent data.
- **Contacts & Reporting Channels:** Who to contact within Legal, InfoSec, or DnA when issues arise.

See also: [Data Deletion](data-deletion.md) and [Data Collection Guidelines](data-collection-guidelines.md).
