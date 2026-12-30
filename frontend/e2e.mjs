import { createHash, randomBytes } from "node:crypto";
import { createServer } from "node:http";
import { chromium } from "playwright";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, rm, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";

const dir = await mkdtemp(join(tmpdir(), "transaudit-"));
const origin = "http://127.0.0.1:18723";

const env = {
  ...process.env,
  TRANSAUDIT_DATABASE_URL:
    "sqlite:///" + join(dir, "test.db").replaceAll("\\", "/"),
  TRANSAUDIT_JUDGE_ENABLED: "false",
};
const isTeam = process.argv.includes("--team");
let mode = "offline";
const judged = [];
const prompts = [];
const ollama = createServer(async (req, res) => {
  let payload = "";
  for await (const chunk of req) payload += chunk;
  const model = payload && JSON.parse(payload).model;
  res.setHeader("Content-Type", "application/json");
  if (mode === "offline") {
    res.writeHead(503).end();
  } else if (req.url === "/api/tags") {
    res.end(
      JSON.stringify({
        models:
          mode === "empty"
            ? []
            : [
                { name: "fixture:small", size: 810000000 },
                { name: "fixture:large", size: 4100000000 },
                { name: "hidden:cloud" },
              ],
      }),
    );
  } else if (req.url === "/api/show") {
    res.end(
      JSON.stringify({
        details: { format: "gguf" },
        capabilities: ["completion"],
      }),
    );
  } else if (req.url === "/api/chat") {
    judged.push(model);
    prompts.push(JSON.parse(payload).messages[0].content);
    res.end(
      JSON.stringify({ done: true, message: { content: '{"issues":[]}' } }),
    );
  } else res.writeHead(404).end();
});
if (!isTeam) {
  ollama.listen(0, "127.0.0.1");
  await once(ollama, "listening");
  env.TRANSAUDIT_JUDGE_ENABLED = "true";
  env.TRANSAUDIT_JUDGE_MODEL = "";
  env.TRANSAUDIT_JUDGE_URL = "http://127.0.0.1:" + ollama.address().port;
}
const credentials = {};
if (isTeam) {
  env.TRANSAUDIT_TEAM_FILE = join(dir, "team.json");
  const users = ["manager", "reviewer", "reviewer", "adjudicator"].map(
    (role, i) => {
      const name = ["manager", "first", "second", "resolve"][i];
      const key = randomBytes(32).toString("base64url");
      credentials[name] = key;
      return {
        name,
        role,
        workspace: "test",
        digest: createHash("sha256").update(key).digest("hex"),
      };
    },
  );
  await writeFile(env.TRANSAUDIT_TEAM_FILE, JSON.stringify(users));
}
const server = spawn("python", ["tests/browser_server.py", join(dir, "end")], {
  env,
  cwd: "..",
  stdio: ["pipe", "pipe", "inherit"],
});
let browser;
try {
  browser = await chromium.launch({
    channel: process.env.CHROME_CHANNEL || undefined,
  });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 960 },
    acceptDownloads: true,
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.setDefaultTimeout(25000);
  {
    let connected = false;
    for (let i = 0; i < 75 && !connected; i++) {
      try {
        connected = (
          await fetch(origin + "/health", { signal: AbortSignal.timeout(2000) })
        ).ok;
      } catch (e) {
        await delay(400);
      }
    }
    assert(connected, "Local test server did not respond");
  }
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).first().click();
  const snap = async (name) => {
    if (process.env.SCREENSHOTS)
      await page.screenshot({
        path: resolve("../.scratch/picker-shots/" + name + ".png"),
      });
  };
  await page.goto(origin);
  const login = async (name) => {
    await page.getByLabel("Access key").fill(credentials[name]);
    await click("Sign in");
  };
  if (isTeam) await login("manager");
  await page.getByText("Start your first evaluation").waitFor();
  await snap("welcome");
  await click("Load demo");
  await page.getByText("156 translations", { exact: false }).waitFor();
  const domain = page.getByLabel("Evaluation domain");
  assert.equal(await domain.inputValue(), "healthcare");
  const toggle = page.getByLabel("Include local Ollama judge");
  if (isTeam) {
    assert.equal(await toggle.count(), 0);
  } else {
    assert(!(await toggle.isChecked()));
    await toggle.check();
    await page.getByText(/Cannot reach Ollama/).waitFor();
    assert(
      await page.getByRole("button", { name: "Run evaluation" }).isDisabled(),
    );
    mode = "empty";
    await click("Refresh models");
    await page.getByText(/No local text models/).waitFor();
    mode = "ready";
    await toggle.uncheck();
  }
  await snap("mapping");
  await click("Run evaluation");
  await page.getByText("Screening by model").waitFor();
  await page.locator(".recharts-bar-rectangle").first().waitFor();
  await snap("dashboard");
  await click("Validation");
  const demoLabels = page.waitForEvent("download");
  await page.getByRole("link", { name: "synthetic labels" }).click();
  const savedLabels = await readFile(await (await demoLabels).path());
  assert.equal(JSON.parse(savedLabels).annotations.length, 36);
  await page.getByLabel("Completed labels").setInputFiles({
    name: "labels.json",
    mimeType: "application/json",
    buffer: savedLabels,
  });
  await click("Validate labels");
  await page.getByText("Validation by category").waitFor();
  await page.getByText("36 / 156").waitFor();
  await snap("validation");
  await click("Regression tests");
  await page.getByLabel("Estimate 95% intervals for reference metrics").check();
  await click("Compare revisions");
  await page.getByText("52 matched translations").waitFor();
  await page.getByText("35 regressed").waitFor();
  await page
    .getByText("39 reference pairs in 39 source groups", { exact: false })
    .waitFor();
  const metrics = page.getByRole("table", { name: "Reference metric changes" });
  await metrics.getByText("95% interval").waitFor();
  await snap("regression");
  const report = page.waitForEvent("download");
  await click("Regression JSON");
  const changes = JSON.parse(await readFile(await (await report).path()));
  assert.equal(changes.new_critical, 17);
  assert.equal(changes.bootstrap.resamples, 1000);
  await metrics.getByText(changes.bootstrap.ci95.bleu.join(" to ")).waitFor();
  await click("Activity log");
  await page.getByText("Validation completed").first().waitFor();
  if (isTeam) {
    await click("Validation");
    await page.locator("[name=first]").selectOption("first");
    await page.locator("[name=second]").selectOption("second");
    await page.locator("[name=adjudicator]").selectOption("resolve");
    await click("Assign reviewers");
    await page.getByText("Evaluate panel decisions").waitFor();
    await click("Sign out");
    for (const name of ["first", "second", "resolve"]) {
      await login(name);
      await page.getByText("Submit decision").waitFor();
      assert(!(await page.locator("body").innerText()).includes("model_a"));
      if (name === "first")
        await page.getByLabel("No translation error").check();
      else await page.getByLabel("Mistranslation").selectOption("major");
      if (name === "resolve") await page.getByText("Reviewer 1").waitFor();
      await click("Submit decision");
      await page.getByText("Decision submitted").waitFor();
      await click("Sign out");
    }
    await login("manager");
    await page.getByText("Screening by model").waitFor();
    await click("Validation");
    await click("Evaluate panel decisions");
    await page.getByText("1 / 156").waitFor();
    console.log(
      "PASS: manager assignment, two private reviewer submissions, disagreement, adjudication and panel scoring",
    );
  }
  await click("Human review");

  await page.getByLabel("Decision for duration_mismatch").first().waitFor();
  await snap("review");
  const candidate = page.locator(".candidate").nth(1);
  await candidate
    .getByLabel("Decision for duration_mismatch")
    .selectOption("confirmed");
  await candidate
    .getByLabel("Reviewer notes")
    .fill("Check duration against Arabic.");
  await candidate
    .getByLabel("Corrected English")
    .fill("I waited for two hours.");
  await candidate.getByText("Save review").click();
  await page.getByText(/Review saved/).waitFor();
  await page.reload();
  await page.getByLabel("Reviewer notes").nth(1).waitFor();
  assert.equal(
    await page.getByLabel("Reviewer notes").nth(1).inputValue(),
    "Check duration against Arabic.",
  );
  await click("Blind review");
  await page.getByRole("heading", { name: "Candidate A" }).first().waitFor();
  assert(!(await page.locator("body").innerText()).includes("model_b"));
  await page.reload();
  await page.getByRole("heading", { name: "Candidate A" }).first().waitFor();
  assert(!(await page.locator("body").innerText()).includes("model_b"));
  await click("Reveal models");
  await click("Reports");
  await page.getByText("Methods and coverage").waitFor();
  await page.getByText("Domain · Healthcare").waitFor();
  const pdf = await page.pdf({
    format: "A4",
    landscape: true,
    printBackground: true,
  });
  assert(pdf.length > 5000);
  for (const kind of ["JSON", "CSV", "XLSX"]) {
    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: kind }).click();
    const bytes = await readFile(await (await download).path());
    assert(bytes.length > 1000);
    if (kind === "JSON")
      assert.equal(JSON.parse(bytes).summary.model_b.confirmed, 1);
  }
  for (const title of [
    "Datasets",
    "Translation comparison",
    "Model benchmarking",
    "Evaluation history",
    "Settings",
    "Error analysis",
  ]) {
    await click(title);
    await page.locator("main .panel").first().waitFor();
  }
  await click("New evaluation");
  assert.equal(await domain.inputValue(), "general");
  await page
    .locator("input[type=file]")
    .setInputFiles("../examples/sample.xlsx");
  await page.getByText("156 translations", { exact: false }).waitFor();
  await click("Run evaluation");
  await page.getByText("Screening by model").waitFor();
  if (!isTeam) {
    assert.deepEqual(judged, []);
    await click("Settings");
    await page.getByLabel("Default domain").selectOption("finance");
    await page.getByText(/debit versus credit/).waitFor();
    await click("Find models");
    const preference = page.getByLabel("Preferred audit model");
    await preference.selectOption("fixture:small");
    assert(!(await preference.innerText()).includes("hidden:cloud"));
    await click("Save defaults");
    await page.reload();
    await page.getByText(/Preferred model.*fixture:small/).waitFor();
    await click("New evaluation");
    assert.equal(await domain.inputValue(), "finance");
    assert(!(await toggle.isChecked()));
    await toggle.check();
    const picker = page.getByRole("combobox", {
      name: "Audit model",
      exact: true,
    });
    await page.getByText(/Connected.*2 local models/).waitFor();
    assert.equal(await picker.inputValue(), "fixture:small");
    await picker.selectOption("fixture:large");
    await page.getByLabel("Upload dataset").setInputFiles({
      name: "demo-judge.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("source_ar,model_a\nمرحبا,Hello\n"),
    });
    await page.getByText(/1 translation .*fixture:large/).waitFor();
    assert.equal(await domain.inputValue(), "finance");
    await domain.selectOption("custom");
    const startButton = page.getByRole("button", { name: "Run evaluation" });
    assert(await startButton.isDisabled());
    await page.getByLabel("Arabic term 1").fill("مرحبا");
    await page.getByLabel("English alternatives 1").fill("Hello | Hi");
    await click("Add term");
    assert(await startButton.isDisabled());
    await click("Remove term 2");
    assert(await startButton.isEnabled());
    await domain.scrollIntoViewIfNeeded();
    await snap("custom-glossary");
    assert.equal(await picker.inputValue(), "fixture:large");
    await click("Refresh models");
    await page.getByText(/Connected.*2 local models/).waitFor();
    assert.equal(await picker.inputValue(), "fixture:large");
    await picker.scrollIntoViewIfNeeded();
    await snap("judge-picker");
    await page.setViewportSize({ width: 390, height: 844 });
    await picker.scrollIntoViewIfNeeded();
    await snap("judge-mobile");
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    await page.setViewportSize({ width: 1440, height: 960 });
    await click("Run evaluation");
    await page.getByText("Screening by model").waitFor();
    await click("Reports");
    await page
      .getByText(/Semantic checks.*fixture:large.*1 \/ 1 completed/)
      .waitFor();
    assert.deepEqual(judged, ["fixture:large"]);
    assert.match(prompts[0], /specialized terms/);
    assert(!prompts[0].includes("Hello | Hi"));
    await page.getByText("Domain · Custom glossary").waitFor();
    await page.locator("summary").filter({ hasText: "View glossary" }).click();
    await page.getByText("Hello, Hi").waitFor();
    await click("Overview");
    console.log(
      "PASS: local picker, offline, empty, refresh, defaults, override and judge report",
    );
  }
  await click("Toggle color mode");
  await click("Collapse sidebar");
  await click("Collapse sidebar");
  await page.setViewportSize({ width: 390, height: 844 });
  await delay(300);
  await snap("mobile");
  assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log(
    "PASS: demo, XLSX upload, charts, review, reload, blind/reveal, CSV/XLSX/JSON, navigation, dark mobile",
  );
} finally {
  if (ollama.listening) ollama.close();
  await browser?.close();
  if (server.exitCode === null) {
    const exit = once(server, "exit");
    await writeFile(join(dir, "end"), "end");
    await exit;
  }
  await rm(dir, { recursive: true, force: true });
}
