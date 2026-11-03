# gh commands for pr-review-comments

`scripts/collect_comments.py` runs the GraphQL query below itself. These are the exact calls, for reference or manual use; if the query here and `QUERY` in the script differ, the script wins. `<o>`, `<r>`, `<PR>` are placeholders; never splice comment text into them.

## PR state (preflight)

```bash
gh pr view <PR> --repo <o>/<r> --json number,state,headRefName,headRefOid,headRepository,isCrossRepository,maintainerCanModify
```

## Review threads, top-level comments and reviews (GraphQL)

```bash
gh api graphql -f query='
query($owner:String!, $name:String!, $pr:Int!, $threadsAfter:String, $commentsAfter:String, $reviewsAfter:String) {
  viewer { login }
  repository(owner:$owner, name:$name) {
    pullRequest(number:$pr) {
      author { login __typename }
      reviewThreads(first:100, after:$threadsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line originalLine
          comments(first:100) {
            totalCount
            nodes { id databaseId body url path line isMinimized author { login __typename } }
          }
        }
      }
      comments(first:100, after:$commentsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { id databaseId body url isMinimized author { login __typename } }
      }
      reviews(first:100, after:$reviewsAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { id databaseId body url state author { login __typename } }
      }
    }
  }
}' -f owner=<o> -f name=<r> -F pr=<PR>
```

Pass `-f threadsAfter=<endCursor>` (and the other two) to fetch the next page. `gh api graphql --paginate` does not page the nested `comments` connection, so the script pages the three top-level connections itself and marks a thread `truncated` when `comments.totalCount` exceeds the 100 it received.

## Reading a file at the PR head (replies-only fork PRs)

```bash
gh api -X GET 'repos/<fork>/contents/<contentsPath>' -f ref=<headRefOid>
```

`<contentsPath>` is the collector's per-thread `contentsPath`: the file path percent-encoded with `/` kept, so it holds only `[A-Za-z0-9._~/%-]` and is safe in single quotes. The ref goes in `-f`, never in the endpoint. Never paste the raw `path` into a command.

## Post-time check

```bash
python3 scripts/collect_comments.py --repo <o>/<r> --pr <PR> --compare <tmp>/triage-snapshot.json
```

Prints `{"changed": [{"id", "reason"}]}`; skip the drafts for those ids.

## Posting

Thread reply, to the root comment's `databaseId` (the `id` of the thread is a GraphQL node id and is not used here):

```bash
gh api -X POST repos/<o>/<r>/pulls/<PR>/comments/<root databaseId>/replies -F body=@<draft-file>
```

Combined top-level comment:

```bash
gh pr comment <PR> --repo <o>/<r> --body-file <draft-file>
```

## CI status (check once, no waiting)

```bash
gh pr checks <PR> --repo <o>/<r>
```

## Never

`resolveReviewThread` and every other resolve or unresolve mutation, `--watch` on checks, `git push --force`.
