#!/usr/bin/env bash
# Deletes inference profiles created by evals, and their associated IAM inline policies.
# Run after each eval iteration to avoid leaving test resources in your AWS account.
#
# Usage: bash evals/teardown.sh
# Requires: aws CLI, authenticated (run `wk login` first if needed)

set -euo pipefail

REGION="us-east-1"

PROFILES=(
  "platform-automation-sarah-kim"
  "grc-tag-automation-jeff-rudnick"
  "ds-research-assistant-priya-patel"
)

IAM_ENTRIES=(
  "sarah-kim-agent-bedrock:bedrock-invoke-platform-automation-sarah-kim"
  "jeff-rudnick-agent-bedrock:bedrock-invoke-grc-tag-automation-jeff-rudnick"
  "priya-patel-agent-bedrock:bedrock-invoke-ds-research-assistant-priya-patel"
)

echo "==> Deleting inference profiles..."
for profile_name in "${PROFILES[@]}"; do
  arn=$(aws bedrock list-inference-profiles \
    --region "$REGION" \
    --query "inferenceProfileSummaries[?inferenceProfileName=='${profile_name}'].inferenceProfileArn" \
    --output text 2>/dev/null || true)

  if [[ -n "$arn" && "$arn" != "None" ]]; then
    echo "    Deleting profile: $profile_name ($arn)"
    aws bedrock delete-inference-profile \
      --inference-profile-identifier "$arn" \
      --region "$REGION"
  else
    echo "    Not found (already deleted or never created): $profile_name"
  fi
done

echo ""
echo "==> Removing IAM inline policies..."
for entry in "${IAM_ENTRIES[@]}"; do
  user_name="${entry%%:*}"
  policy_name="${entry##*:}"

  exists=$(aws iam list-user-policies \
    --user-name "$user_name" \
    --query "PolicyNames[?@=='${policy_name}']" \
    --output text 2>/dev/null || true)

  if [[ -n "$exists" ]]; then
    echo "    Removing policy: $policy_name from user: $user_name"
    aws iam delete-user-policy \
      --user-name "$user_name" \
      --policy-name "$policy_name"
  else
    echo "    Not found (already removed or never created): $policy_name on $user_name"
  fi
done

echo ""
echo "Done."
