import { CHECK_NAME, WORKFLOW_FILE } from "./config.mjs";

const API = "https://api.github.com";

function headers(token, extra = {}) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "mary-pre-check",
    ...extra,
  };
}

async function request(url, token, fetchImpl) {
  const response = await fetchImpl(url, { headers: headers(token) });
  if (!response.ok) {
    const failure = new Error(`github ${response.status}`);
    failure.code = "api_error";
    throw failure;
  }
  return response;
}

async function send(method, url, token, fetchImpl, payload) {
  const response = await fetchImpl(url, {
    method,
    headers: headers(token, { "Content-Type": "application/json" }),
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  if (!response.ok) {
    const failure = new Error(`github ${response.status}`);
    failure.code = "api_error";
    throw failure;
  }
  return response;
}

function suiteId(value) {
  if (typeof value === "number" && Number.isInteger(value) && value > 0) return String(value);
  if (typeof value === "string" && /^[1-9][0-9]*$/.test(value)) return value;
  return null;
}

async function paginate(url, token, fetchImpl) {
  const items = [];
  let next = url;
  let pages = 0;
  while (next) {
    pages += 1;
    if (pages > 20) return { items, complete: false };
    const response = await request(next, token, fetchImpl);
    const body = await response.json();
    if (Array.isArray(body)) items.push(...body);
    else return { body, complete: true };
    const link = response.headers.get("link") ?? "";
    const match = /<([^>]+)>;\s*rel="next"/.exec(link);
    next = match ? match[1] : "";
  }
  return { items, complete: true };
}

export function githubFetch({ token, repo, fetchImpl = globalThis.fetch }) {
  const root = `${API}/repos/${repo}`;
  return {
    async getPull(number) {
      const response = await request(`${root}/pulls/${number}`, token, fetchImpl);
      const body = await response.json();
      return {
        state: body.state === "open" && body.merged !== true ? "open" : body.state,
        draft: body.draft === true,
        baseRef: body.base?.ref ?? "",
        baseSha: body.base?.sha ?? "",
        headSha: body.head?.sha ?? "",
        title: body.title ?? "",
        body: body.body ?? "",
      };
    },
    async getPullPayload(number) {
      const response = await request(`${root}/pulls/${number}`, token, fetchImpl);
      const body = await response.json();
      return {
        number: body.number,
        state: body.state,
        draft: body.draft === true,
        user: { login: body.user?.login ?? "" },
        title: body.title ?? "",
        body: body.body ?? "",
        base: { ref: body.base?.ref ?? "", sha: body.base?.sha ?? "" },
        head: {
          ref: body.head?.ref ?? "",
          sha: body.head?.sha ?? "",
          repo: { full_name: body.head?.repo?.full_name ?? "" },
        },
      };
    },
    async listPullFiles(number) {
      const page = await paginate(`${root}/pulls/${number}/files?per_page=100`, token, fetchImpl);
      return { files: page.items, complete: page.complete };
    },
    async listPullCommits(number) {
      const page = await paginate(`${root}/pulls/${number}/commits?per_page=100`, token, fetchImpl);
      const commits = (page.items ?? []).map((item) => ({
        sha: item.sha,
        message: item.commit?.message ?? "",
      }));
      return { commits, complete: page.complete };
    },
    async compare(base, head) {
      const response = await request(`${root}/compare/${base}...${head}`, token, fetchImpl);
      const body = await response.json();
      const truncated = body.files?.length >= 300 || body.commits?.length >= 250;
      return {
        status: body.status,
        files: body.files ?? [],
        commits: (body.commits ?? []).map((item) => ({ sha: item.sha, message: item.commit?.message ?? "" })),
        complete: !truncated,
      };
    },
    async getRef(ref) {
      const response = await request(`${root}/git/ref/${ref}`, token, fetchImpl);
      const body = await response.json();
      return { sha: body.object?.sha ?? "" };
    },
    async listWorkflowRuns({ created, workflow }) {
      const url = `${root}/actions/workflows/${workflow}/runs?created=${encodeURIComponent(created)}&per_page=100`;
      const response = await request(url, token, fetchImpl);
      const body = await response.json();
      const runs = body.workflow_runs ?? [];
      return { runs, complete: runs.length < 100 && body.total_count === runs.length || runs.length === body.total_count };
    },
    async listJobs(runId) {
      const response = await request(`${root}/actions/runs/${runId}/jobs?per_page=100`, token, fetchImpl);
      const body = await response.json();
      const jobs = Array.isArray(body.jobs) ? body.jobs : [];
      return { jobs, complete: Number.isInteger(body.total_count) && jobs.length === body.total_count };
    },
    async getWorkflowRun(id) {
      const response = await request(`${root}/actions/runs/${id}`, token, fetchImpl);
      const body = await response.json();
      return {
        id: body.id,
        path: body.path ?? "",
        event: body.event ?? "",
        status: body.status ?? "",
        conclusion: body.conclusion ?? null,
        head_branch: body.head_branch ?? "",
        head_sha: body.head_sha ?? "",
        actor: body.actor?.login ?? "",
        triggering_actor: body.triggering_actor?.login ?? "",
        html_url: body.html_url ?? "",
        check_suite_id: suiteId(body.check_suite_id) ?? suiteId(body.check_suite?.id),
      };
    },
    async dispatchWorkflow(workflow, { ref, inputs }) {
      const response = await send("POST", `${root}/actions/workflows/${workflow}/dispatches`, token, fetchImpl, {
        ref,
        inputs,
        return_run_details: true,
      });
      const body = await response.json();
      return { runId: body.workflow_run_id ?? null, htmlUrl: body.html_url ?? "" };
    },
    async cancelRun(id) {
      await send("POST", `${root}/actions/runs/${id}/cancel`, token, fetchImpl);
    },
    async createCheckRun({ sha, conclusion, output, detailsUrl }) {
      const response = await send("POST", `${root}/check-runs`, token, fetchImpl, {
        name: CHECK_NAME,
        head_sha: sha,
        status: "completed",
        conclusion,
        details_url: detailsUrl,
        output,
      });
      await response.text();
    },
    async listRunsForHead(sha) {
      const runs = [];
      let next = `${root}/actions/workflows/${WORKFLOW_FILE}/runs?head_sha=${encodeURIComponent(sha)}&per_page=100`;
      let pages = 0;
      let total = null;
      while (next) {
        pages += 1;
        if (pages > 20) return { runs, complete: false };
        const response = await request(next, token, fetchImpl);
        const body = await response.json();
        if (!Array.isArray(body.workflow_runs) || !Number.isInteger(body.total_count)) return { runs, complete: false };
        if (total === null) total = body.total_count;
        else if (body.total_count !== total) return { runs, complete: false };
        for (const item of body.workflow_runs) {
          const run = item && typeof item === "object" ? item : {};
          runs.push({
            id: run.id,
            path: run.path ?? "",
            event: run.event ?? "",
            head_branch: run.head_branch ?? "",
            head_sha: run.head_sha ?? "",
            check_suite_id: suiteId(run.check_suite_id) ?? suiteId(run.check_suite?.id),
          });
        }
        const link = response.headers.get("link") ?? "";
        const match = /<([^>]+)>;\s*rel="next"/.exec(link);
        if (!match) next = "";
        else if (match[1].startsWith(`${API}/`)) next = match[1];
        else return { runs, complete: false };
      }
      return { runs, complete: runs.length === total };
    },
    async listCheckRuns(sha, name) {
      const filter = name ? `&check_name=${encodeURIComponent(name)}&filter=all` : "";
      const response = await request(`${root}/commits/${sha}/check-runs?per_page=100${filter}`, token, fetchImpl);
      const body = await response.json();
      const runs = body.check_runs ?? [];
      return { check_runs: runs, complete: runs.length === body.total_count };
    },
    async listPushRuns(sha) {
      const url = `${root}/actions/workflows/mary-pre-check.yml/runs?event=push&head_sha=${sha}&per_page=100`;
      const response = await request(url, token, fetchImpl);
      const body = await response.json();
      return { runs: body.workflow_runs ?? [], complete: true };
    },
    async listArtifacts(runId) {
      const response = await request(`${root}/actions/runs/${runId}/artifacts?per_page=100`, token, fetchImpl);
      const body = await response.json();
      return { artifacts: body.artifacts ?? [], complete: (body.artifacts ?? []).length === body.total_count };
    },
    async downloadArtifact(id) {
      const response = await fetchImpl(`${root}/actions/artifacts/${id}/zip`, {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "mary-pre-check",
        },
        redirect: "follow",
      });
      if (!response.ok) {
        const failure = new Error(`github ${response.status}`);
        failure.code = "api_error";
        throw failure;
      }
      return Buffer.from(await response.arrayBuffer());
    },
  };
}
