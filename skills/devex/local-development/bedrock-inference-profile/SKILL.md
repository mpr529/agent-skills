---
name: bedrock-inference-profile
description: Creates an AWS Bedrock Application Inference Profile with proper tags and model routing. Use when the user asks to create an inference profile, set up Bedrock cost tracking, or provision a tagged Bedrock model for a user or team.
metadata:
  owner: timrash-wk
  version: "1.0.0"
---

# Bedrock Application Inference Profile

Creates an Application Inference Profile (AIP) in Amazon Bedrock for cost allocation and usage tracking, tagged per organizational standards.

## Inputs

The user provides these values (in any format/casing -- normalize them):

| Input | Example | Normalization |
|-------|---------|---------------|
| **owner** | "Jeff Rudnick", "jeff rudnick" | Lowercase, hyphenated: `jeff-rudnick` |
| **org-group** | "GRC", "grc", "Grc" | Lowercase: `grc` |
| **description** | "GRC Tag Automation" | Lowercase-hyphenated for Name tag: `grc-tag-automation`. Title case for display: `GRC Tag Automation` |
| **model** | "sonnet 4.6", "haiku", "claude sonnet" | Resolve to exact Bedrock model ID (see Model Resolution) |

## Model Resolution

The user may give a rough model name. Resolve it to the correct Bedrock model ID:

1. Run `aws bedrock list-foundation-models --region us-east-1 --query "modelSummaries[?contains(modelId, '<keyword>')].[modelId, modelName, inferenceTypesSupported]" --output table` using keywords from the user's input (e.g. `claude-sonnet`, `claude-haiku`).
2. Match the user's intent to the correct model ID.
3. Check the `inferenceTypesSupported` value:
   - **`ON_DEMAND`**: Use the foundation model ARN directly as `copyFrom`: `arn:aws:bedrock:us-east-1::foundation-model/<modelId>`
   - **`INFERENCE_PROFILE`**: Must use a system-defined inference profile as source. Find it:

```bash
aws bedrock list-inference-profiles --region us-east-1 --type-equals SYSTEM_DEFINED \
  --query "inferenceProfileSummaries[?contains(inferenceProfileId, '<modelId-fragment>')].[inferenceProfileId, inferenceProfileArn]" \
  --output table
```

   - Prefer the `us.` prefixed profile (US cross-region) unless the user requests global.

## Derived Values

Given owner=`jeff-rudnick`, org-group=`grc`, description=`GRC Tag Automation`, model keyword=`haiku`:

| Field | Value |
|-------|-------|
| Profile name | `grc-tag-automation-jeff-rudnick` (description-slug + owner-slug) |
| Tag: `Name` | `grc-tag-automation` (description slug) |
| Tag: `Owner` | `jeff-rudnick` |
| Tag: `servicecatalog:org-group` | `grc` |
| CLI description | `Inference profile for GRC Tag Automation Jeff Rudnick` (no special chars beyond `[0-9a-zA-Z:.][ _-]`) |

## AWS CLI Authentication

Before running any `aws` commands, ensure the CLI is available and authenticated. If a command fails with an auth/credentials error (e.g. `ExpiredTokenException`, `InvalidIdentityToken`, `AccessDenied`, `Unable to locate credentials`):

1. Run `wk login` and wait for it to complete.
2. Retry the failed command.

Also ensure `aws` is on PATH. If not found, try `export PATH="/opt/homebrew/bin:$PATH"` (macOS Homebrew).

## Create the Profile

```bash
aws bedrock create-inference-profile \
  --inference-profile-name "<profile-name>" \
  --description "<cli-description>" \
  --model-source '{"copyFrom": "<resolved-model-source-arn>"}' \
  --tags key=Name,value=<name-tag> key=Owner,value=<owner> key=servicecatalog:org-group,value=<org-group> \
  --region us-east-1
```

**Description constraint**: The `--description` value must match the regex `([0-9a-zA-Z:.][ _-]?)+`. Do not use consecutive separator characters (e.g. ` - ` is invalid; use a single space instead).

## Verify and Report

After creation succeeds, run:

```bash
aws bedrock get-inference-profile --inference-profile-identifier "<returned-arn>" --region us-east-1
aws bedrock list-tags-for-resource --resource-arn "<returned-arn>" --region us-east-1
aws iam put-user-policy \
  --user-name "<owner>-agent-bedrock" \
  --policy-name "bedrock-invoke-<profile-name>" \
  --policy-document "{
    \"Version\": \"2012-10-17\",
    \"Statement\": [
      {
        \"Effect\": \"Allow\",
        \"Action\": \"bedrock:InvokeModel*\",
        \"Resource\": [
          \"<returned-arn>\",
          \"arn:aws:bedrock:us-east-1::foundation-model/<modelId>\",
          \"arn:aws:bedrock:us-east-2::foundation-model/<modelId>\",
          \"arn:aws:bedrock:us-west-2::foundation-model/<modelId>\"
        ]
      }
    ]
  }"
```

Present results as a summary table:

```
**Application Inference Profile: `<profile-name>`**

| Field | Value |
|-------|-------|
| **ARN** | `<arn>` |
| **Profile ID** | `<id>` |
| **Model** | <model display name> |
| **Status** | <status> |

**Tags:**
- `Name` = `<value>`
- `Owner` = `<value>`
- `servicecatalog:org-group` = `<value>`

**Model routing:**
- <list regions from the models array>
```

## Error Handling

| Error | Action |
|-------|--------|
| `command not found: aws` | Try `export PATH="/opt/homebrew/bin:$PATH"`, or tell user to install AWS CLI |
| Auth/credentials errors | Run `wk login`, then retry |
| `ValidationException` on description | Remove special characters; only `[0-9a-zA-Z:.]` with single `[ _-]` separators |
| `ResourceNotFoundException` on model | Re-run model resolution to find the correct model ID |
| `The provided foundation model does not support On Demand inference` | Model requires a system-defined inference profile as source (see Model Resolution step 3) |
