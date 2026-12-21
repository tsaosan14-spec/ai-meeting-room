# Weizhuo · Your AI roundtable

[简体中文](README.md) · **English**　 /　Stable · v1.0.0　 /　[MIT](LICENSE)

**Bring a decision you’re stuck on. See where the answers differ, challenge an assumption, and leave with a small next step.**

Weizhuo runs a group chat in your browser. You choose who speaks next, add constraints as you go, and make the final call. Click a point in the meeting notes to see who said it and read the original message.

> Try the built-in walkthrough without an account or API key. Looking for Codex, Gemini Neon or the four-person room? See the [development branch](https://github.com/tsaosan14-spec/ai-meeting-room/tree/ui/immersive-room).

## What would you ask?

> I have two weekends to build a way to find things I’ve saved across different apps. Should I start with automatic imports or a search box? I want to keep saving things in the original apps.

Try a follow-up after the first answers come in.

> Assume one platform won’t let me export my saved items. Which part of your plan still works? What could I test this Saturday without writing an integration?

That second question gives you something concrete to compare. Look for an overlooked constraint, a workable alternative, or a claim you can verify. Several models can agree and still share the same blind spot.

## Run it locally

1. [Download this branch as a ZIP](https://github.com/tsaosan14-spec/ai-meeting-room/archive/refs/heads/main.zip) and extract it. Open a terminal in the folder containing `server.py`.
2. Use **Python 3.11 or 3.12**. The web app uses the standard library. No keys or extra packages are needed for the walkthrough.
3. Run the command below. On Windows, you can also double-click `启动智囊团.cmd` if Python and any required environment variables are available to the launcher.

~~~sh
python -B -X utf8 server.py
~~~

Open [the local app](http://127.0.0.1:18772/). Keep the terminal open. When finished, end the meeting and press **Ctrl+C** in the terminal.

## Your first meeting

The interface is in Chinese. These are the labels you’ll see.

1. Choose **新议题** (New topic) and keep the sample question about cross-platform bookmarks.
2. Select **离线演练** (Offline demo) and press **开始离线演练**. The example uses scripted responses. Other questions get generic prompts. No model is called.
3. To discuss your own question with live models, set `DEEPSEEK_API_KEY` before starting the server. Restart it and select DeepSeek. The optional Gemini API pairing also requires `GEMINI_API_KEY`. Check the estimate before approving any paid call.
4. At **等你继续** (Waiting for you), add a constraint with **插话**, call on someone by name, or request another round. Turn on **头脑风暴** (Brainstorm) to challenge assumptions and combine ideas.
5. Open **会议秘书** (Meeting notes) to trace a takeaway to its source. Choose **结束会议** (End meeting) to save a Markdown report in `reports/`.

## Choose a setup

| Setup | What happens |
| --- | --- |
| 节省 · Economy | Flash proposes and revises a plan on its own. |
| 均衡 · Balanced | Flash proposes, Pro reviews, then Flash revises. |
| 深度 · Deep | Pro and Flash answer independently, with more room for follow-up. |
| Cross-provider | Gemini and DeepSeek Flash use their respective APIs. |

For independent opening answers, choose Deep. In Balanced mode, Pro sees Flash’s proposal.

## Costs and privacy

- **Local storage.** Reports and recovery data are plain text in `reports/`. Keep the server on localhost. Never put credentials in a topic or attachment.
- **Live requests.** Participating providers receive the question, relevant materials, follow-ups and shared discussion. Optional search sends a query externally. Pause stops new work. Requests already sent may still complete and incur charges.
- **Budget.** The app caps its estimate at CNY 1 per meeting. Each call reserves its upper estimate for the whole meeting. Unused reserves are not released in this version. Provider billing can differ. A meeting can end before the turn limit if the next request exceeds the remaining budget.

## Does a group help?

Try the same question with a single model first. Compare what each answer changes about your next step and how much time it takes to read. Run `python benchmark.py` to preview the included comparison without sending a request.

[Example](EXAMPLE.md) · [Detailed guide in Chinese](https://github.com/tsaosan14-spec/ai-meeting-room/blob/20ac00248a83c53de2db04d8c63d691a75e9308e/README.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
