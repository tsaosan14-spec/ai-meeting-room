# Weizhuo · Your AI roundtable

[简体中文](README.md) · **English**　 /　[v1.1.0](CHANGELOG.md)　 /　[MIT](LICENSE)

**Bring AI models from different providers and local agents to the same table.**

Invite Codex and Gemini Neon through the official command-line clients on your computer. They join DeepSeek Pro and Flash as peers. Each answers independently in the opening round. You can challenge any answer, ask someone to respond, or add a constraint that changes the discussion.

## Who can join?

| Participant | Connection | Availability |
| --- | --- | --- |
| DeepSeek Pro and Flash | DeepSeek API | Available in v1.1 |
| Gemini Neon | Local Antigravity CLI | Available in the three- and four-person rooms |
| OpenAI Codex | Local Codex CLI | Available in the four-person room |
| WorkBuddy | Client integration | Planned |
| DeepSeek Harness | Client integration | Planned |

**Start with DeepSeek.** Every live meeting requires a DeepSeek API key. On Windows x64, you can add Neon using your Google AI Pro account, then add Codex using your ChatGPT login. See [setup and costs](#setup).

> The clients run locally and contact their providers. Meetings can use subscription allowances or credits. The cash budget shown in Weizhuo covers DeepSeek only. For a scripted offline walkthrough, use [v1.0.0](https://github.com/tsaosan14-spec/ai-meeting-room/tree/v1.0.0).

## What would you ask?

> I have two weekends to build a way to find things I’ve saved across different apps. Should I start with automatic imports or a search box? I want to keep saving things in the original apps.

Try a follow-up after the first answers come in.

> Assume one platform won’t let me export my saved items. Which part of your plan still works? What could I test this Saturday without writing an integration?

That second question gives you something concrete to compare. Look for an overlooked constraint, a workable alternative, or a claim you can verify. Several models can agree and still share the same blind spot.

## Run it locally

1. [Download v1.1.0 as a ZIP](https://github.com/tsaosan14-spec/ai-meeting-room/archive/refs/tags/v1.1.0.zip) and extract it. Open a terminal in the folder containing `server.py`.
2. Use **Python 3.11 or 3.12**. The web app uses the standard library. Set `DEEPSEEK_API_KEY` in the environment of the process that starts the server. The public server does not load a .env file.
3. Run the command below. On Windows, you can also double-click `启动智囊团.cmd` if Python and any required environment variables are available to the launcher.

~~~sh
python -B -X utf8 server.py
~~~

Open [the local app](http://127.0.0.1:18774/). Keep the terminal open. When finished, end the meeting and press **Ctrl+C** in the terminal.

## Your first meeting

The interface is in Chinese. These are the labels you’ll see.

1. Choose **新议题** (New topic). Enter a question, what you already know, and any hard limits.
2. Start with **DeepSeek → 均衡** (Balanced). Pro and Flash answer independently before either sees the other’s answer.
3. Choose **预估并确认** (Estimate and confirm). Review the participants, cost estimate and request limit before approving.
4. At **等你继续** (Waiting for you), add a constraint with **插话**, call on someone by name, or request another round. Turn on **头脑风暴** (Brainstorm) to challenge assumptions and combine ideas.
5. Open **会议秘书** (Meeting notes) to trace a takeaway to its source. Click a participant’s avatar to follow their contributions. Choose **结束会议** (End meeting) to save a Markdown report in `reports/`.

## Choose a setup

| Setup | What happens |
| --- | --- |
| 节省 · Economy | Flash proposes and revises a plan on its own. |
| 均衡 · Balanced | Pro and Flash answer separately, then Flash reviews anonymized ideas. |
| 深度 · Deep | Pro and Flash answer independently, with more room for follow-up. |
| Three participants | Adds Gemini Neon via Antigravity to Pro and Flash. |
| Four participants | Adds Codex via ChatGPT to the three-person room. |

<a id="setup"></a>

<details>
<summary>Set up Neon and Codex on Windows x64</summary>

**Gemini Neon** requires the [official Antigravity CLI](https://antigravity.google/docs/getting-started/?tab=cli) at `reports/antigravity/1.6.1/agy.exe`. Sign in with your personal Google account, verify AI Pro yourself, and set Gemini Neon High as the default. Run this once from the repository to bind that account locally.

~~~sh
python -B -X utf8 -c "import antigravity_client as a; a.pin_account()"
~~~

The app stores a salted account digest. It checks the CLI version by checksum and disables extra Google credits. DeepSeek requests already sent can still cost money if Neon fails.

**Codex** requires the official npm CLI 0.178.0 in the standard per-user Windows location. Sign in with ChatGPT and use **成员中心 → 检查登录** to check the login. Each turn starts a fresh session. The app cannot verify your credit balance. [Codex may consume existing credits](https://help.openai.com/en/articles/12642688) after included usage runs out. Only select this group after confirming you have no additional credits and automatic reload is off.

</details>

## Costs and privacy

- **Local storage.** Reports and recovery data are plain text in `reports/`. Keep the server on localhost. Never put credentials in a topic or attachment.
- **Live requests.** Participating providers receive the question, relevant materials, follow-ups and shared discussion. Optional search sends a query externally. Pause stops new work. Requests already sent may still complete and incur charges.
- **Budget.** The app caps its estimate at CNY 1 per meeting. Successful responses with complete usage figures release unused reserves. Failed or unconfirmed calls keep their reserves. Google and ChatGPT usage are separate. Provider billing can differ. A meeting can end before the turn limit if the next request exceeds the remaining budget.

## Does a group help?

Try the same question with a single model first. Compare what each answer changes about your next step and how much time it takes to read. Run `python benchmark.py` to preview the included comparison without sending a request.

[Example](EXAMPLE.md) · [Detailed guide in Chinese](https://github.com/tsaosan14-spec/ai-meeting-room/blob/a7df739218f479f3b49d96cb827d470467c47253/README.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
