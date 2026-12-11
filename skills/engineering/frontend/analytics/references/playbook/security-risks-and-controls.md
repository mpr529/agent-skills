# Security Risks and Controls for Production Browser Usage

[← Back to Playbook](README.md)

| # | Risk | Control | Required Before |
| --- | --- | --- | --- |
| 1 | Page Titles can include document names | SDK Plugin deletes the page title from all events prior to sending to Amplitude | Autocapture is enabled |
| 2 | Element Text can include PII (email, names, etc) and Customer Data (search terms, document/section names, etc) | SDK Plugin deletes the element text from all events prior to sending to Amplitude | |
| 3 | Parent Label Text can include PII (email, names, etc) and Customer Data (search terms, document/section names, etc) | SDK Plugin deletes the parent label text from all events prior to sending to Amplitude | |
| 4 | Some user actions reported via autocapture provide no to low value, though could provide a vector for data leakage. | `Attribution`, `formInteractions` and `fileInteractions` are disabled within the JS SDK configuration. `element click tracking` and `pageview tracking` are enabled. | |
| 5 | A product/feature initializes their own instance of the SDK and does not include these controls. | SDK initialization will occur at the framework level once and will be done through a facade. The facade will throw if initialization is attempted more than once. Semgrep rule to flag any attempt to 'init'. | General adoption |
| 6 | Precision tracking is instrumented with PII or customer data exposed. | Any change to code that emits an analytic needs a `security +1` and the training is updated to equip security reviewers with awareness of this risk across analytics, logs, etc. Precision analytics are predefined as GRC has setup definitions where each allowed metadata field is defined. | |
| 7 | The controls are rendered inadequate at some point in the future for a reason that cannot be predicted in advance, or some other critical reasons exists for quickly disabling Amplitude | Amplitude integration includes a kill-switch that can be quickly enacted, via feature flag (Launch Darkly). This also allows a per-customer analytics to be disabled. We intend to also enact a longer term kill-switch at the proxy. | Any production usage |

These controls have been accepted by Infosec during a meeting on April 21st by Randy Murrish, Jason Ward and Brett Weiss.

See also: [Web Application Authors — Security & Privacy Guidance](engineering-guide/web-application-authors.md#security--privacy-guidance)
