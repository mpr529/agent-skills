# LaunchDarkly SDK API matrix

Call names, argument order, and credential types for the SDKs these skills generate code for. Each entry was checked against the SDK's published source, not written from memory. For install commands and full init samples, use [SDK recipes](sdk/recipes.md).

Checked on 2026-10-19:

| SDK | Package and version | Source checked |
|---|---|---|
| Node server | `@launchdarkly/node-server-sdk` 9.15.0 (common 2.25.0) | `dist/src/index.d.ts`, `@launchdarkly/js-server-sdk-common` `dist/index.d.ts` |
| Browser client | `@launchdarkly/js-client-sdk` (common 1.34.0) | `@launchdarkly/js-client-sdk-common` `dist/*.d.ts` |
| React | `launchdarkly-react-client-sdk` 3.9.4 | `lib/types/asyncWithLDProvider.d.ts`, `lib/types/useFlags.d.ts` |
| Python server | `launchdarkly-server-sdk` 9.18.2 | `ldclient/__init__.py`, `ldclient/client.py` |
| Go server | `github.com/launchdarkly/go-server-sdk/v7` (default branch) | `ldclient.go` |
| Java server | `com.launchdarkly:launchdarkly-java-server-sdk` (java-core default branch) | `lib/sdk/server/src/main/java/com/launchdarkly/sdk/server/LDClient.java` |
| .NET server | `LaunchDarkly.ServerSdk` (dotnet-core default branch) | `pkgs/sdk/server/src/LdClient.cs` |

## Credentials by SDK type

| SDK type | Credential | Environment variable (typical) | Never |
|---|---|---|---|
| Server: Node, Python, Go, Java, .NET | SDK key (secret) | `LAUNCHDARKLY_SDK_KEY` | Do not put in browser, React, or mobile code |
| Browser and React | Client-side ID (public) | `VITE_LAUNCHDARKLY_CLIENT_SIDE_ID` (Vite), `REACT_APP_LAUNCHDARKLY_CLIENT_SIDE_ID` (Create React App), `NEXT_PUBLIC_LAUNCHDARKLY_CLIENT_SIDE_ID` (Next.js) | Use to initialize a server SDK |

A server SDK and a client SDK in the same app need two different credentials.

## Node server (`@launchdarkly/node-server-sdk`)

- Init: `const client = init(sdkKey)`, then `await client.waitForInitialization({ timeoutSeconds: 5 })`.
- Evaluate: `await client.variation(key, context, defaultValue)`. Typed helpers take the same arguments: `boolVariation`, `stringVariation`, `numberVariation`, `jsonVariation`. Details: `variationDetail`.
- Track: `client.track(key, context, data?, metricValue?)`. Synchronous.
- Flush: `await client.flush()`.

The default value is the last argument.

## Browser client (`@launchdarkly/js-client-sdk`)

- Init: `const client = createClient(clientSideId, context, options)`, then `await client.start()`. Custom endpoints go in `options` as `baseUri`, `streamUri`, and `eventsUri`.
- Evaluate: `client.variation(key, defaultValue)`. Synchronous. There is no context argument, because the context is set at init.
- Track: `client.track(key, data?, metricValue?)`. Synchronous. There is no context argument.
- Flush: `await client.flush()`.

## React (`launchdarkly-react-client-sdk`)

- Init: `asyncWithLDProvider({ clientSideID, context, options })` returns a Promise of a provider component. Render the app inside it.
- Read flags: `const flags = useFlags();` returns the flag set itself. Keys are camelCased (`new-checkout-flow` becomes `newCheckoutFlow`). There is no per-call default. Use `const { newCheckoutFlow } = useFlags();` to destructure one flag.
- Track and evaluate by hand: `useLDClient()` returns the browser client. Use the browser rules above.

## Python server (`launchdarkly-server-sdk`)

- Init: `ldclient.set_config(Config(sdk_key))`, then `client = ldclient.get()`.
- Evaluate: `client.variation(key, context, default)`. Details: `client.variation_detail(key, context, default)`. The SDK has no typed helpers such as `bool_variation`. Use `variation` and cast if needed.
- Track: `client.track(event_name, context, data=None, metric_value=None)`.
- Flush: `client.flush()`.

The default value is the third argument.

## Go server (`github.com/launchdarkly/go-server-sdk/v7`)

- Init: `client, err := ld.MakeClient(sdkKey, 5*time.Second)`, then `defer client.Close()`.
- Evaluate: `BoolVariation(key, context, defaultVal) (bool, error)`, `StringVariation`, `IntVariation`, `Float64Variation`, `JSONVariation(key, context, defaultVal ldvalue.Value) (ldvalue.Value, error)`.
- Track: `TrackEvent(eventName, context) error`; `TrackData(eventName, context, data ldvalue.Value) error`; `TrackMetric(eventName, context, metricValue float64, data ldvalue.Value) error`. The metric value comes before data. Pass `ldvalue.Null()` when there is no data. `nil` is not a valid `ldvalue.Value`.
- Flush: `client.Flush()`. It returns nothing. `FlushAndWait(timeout)` returns a bool.

The default value is the third argument.

## Java server (`launchdarkly-java-server-sdk`)

- Init: `LDClient client = new LDClient(sdkKey)`.
- Evaluate: `boolVariation(key, context, defaultValue)`, `stringVariation`, `intVariation`, `doubleVariation`, `jsonValueVariation(key, context, LDValue defaultValue)`.
- Track: `track(eventName, context)`; `trackData(eventName, context, LDValue data)`; `trackMetric(eventName, context, LDValue data, double metricValue)`.
- Flush: `client.flush()`.

The default value is the third argument.

## .NET server (`LaunchDarkly.ServerSdk`)

- Init: `var client = new LdClient(sdkKey)`.
- Evaluate: `BoolVariation(key, context, defaultValue)`, `IntVariation`, `FloatVariation`, `DoubleVariation`, `StringVariation`, `JsonVariation(key, context, LdValue defaultValue)`.
- Track: `Track(name, context)`; `Track(name, context, LdValue data)`; `Track(name, context, LdValue data, double metricValue)`.
- Flush: `client.Flush()`.

The default value is the third argument.

## SDKs not in this matrix

Ruby, PHP, Erlang, Rust, Haskell, Lua, C and C++, iOS, Android, Flutter, React Native, Vue, Electron, Roku, and edge SDKs are not checked here. Do not write their call names from memory. Read the official SDK docs linked from [SDK recipes](sdk/recipes.md), and tell the user this matrix does not cover that SDK.
