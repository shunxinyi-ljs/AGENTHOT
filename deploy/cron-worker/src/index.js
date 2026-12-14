const GITHUB_API = "https://api.github.com";

async function dispatchCrawl(env, cron) {
  const token = env.GITHUB_TOKEN;
  if (!token) {
    throw new Error("GITHUB_TOKEN secret is not configured");
  }

  const repo = env.GITHUB_REPO || "shunxinyi-ljs/AGENTHOT";
  const workflow = env.GITHUB_WORKFLOW || "crawl-deploy.yml";
  const ref = env.GITHUB_REF || "main";
  const url = `${GITHUB_API}/repos/${repo}/actions/workflows/${workflow}/dispatches`;

  const response = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "User-Agent": "agenthot-cron-worker",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: JSON.stringify({ ref, inputs: { force: false } }),
  });

  if (!response.ok) {
    const detail = (await response.text()).slice(0, 300);
    throw new Error(`workflow dispatch failed: HTTP ${response.status} ${detail}`);
  }

  console.log(`dispatched ${repo}/${workflow}@${ref} from ${cron || "scheduled trigger"}`);
}

export default {
  async scheduled(controller, env) {
    await dispatchCrawl(env, controller.cron);
  },
};
