# 围桌 Weizhuo · 个人 AI 智囊团

**简体中文** · [English](README.en.md)　 /　[v1.1.0](CHANGELOG.md)　 /　[MIT 开源](LICENSE)

**让不同厂商的 AI 模型和本地 Agent 坐到同一张桌上，共同思考你的问题。**

你可以通过电脑上安装的官方命令行客户端，邀请 Codex 和 Gemini Neon 加入 DeepSeek Pro、Flash 的讨论。首轮大家各自作答，提交前看不到彼此的答案。看到分歧，你可以点名追问、补充条件，也可以让他们互相质疑。最后由你做决定。

## 谁能来开会？

| 参会成员 | 接入方式 | 当前状态 |
| --- | --- | --- |
| DeepSeek Pro 和 Flash | DeepSeek API | 已支持 |
| Gemini Neon | 本机 Antigravity CLI | 已支持三人组、四人组 |
| OpenAI Codex | 本机 Codex CLI | 已支持四人组 |
| WorkBuddy | 客户端接入 | 计划中 |
| DeepSeek Harness | 客户端接入 | 计划中 |

**只用 DeepSeek 就能开始。** 所有正式会议都需要 DeepSeek API 密钥。在 Windows x64 上，你可以用 Google AI Pro 账号邀请 Neon，再用 ChatGPT 登录邀请 Codex。[查看接入步骤和费用](#setup)

> 客户端在本机运行，回答问题仍会联网，可能消耗套餐额度或积分。围桌显示的人民币预算只覆盖 DeepSeek。想先用预写案例离线演练，可以下载 [v1.0.0](https://github.com/tsaosan14-spec/ai-meeting-room/tree/v1.0.0)。

## 一场讨论可以这样开始

> 我只有两个周末，想做一个能找回各个平台收藏内容的小工具。用户还是在原 App 里点收藏。我应该先做自动录入，还是先做搜索？

如果大家都开始设计自动录入，你可以随时打断。

> 先停一下。假设有一个平台根本不允许导出收藏，刚才的方案还剩哪些部分能用？这个周六，不对接平台，我能先验证什么？

带着这个问题回看发言，就能区分哪些方案依赖平台授权，哪些今天就能试。即使几位 AI 都同意一个方案，也值得检查它们是否依赖同一个未经验证的前提。

## 在自己的电脑上打开

1. [下载 v1.1.0 ZIP](https://github.com/tsaosan14-spec/ai-meeting-room/archive/refs/tags/v1.1.0.zip)，解压后进入包含 `server.py` 的文件夹。
2. 准备 **Python 3.11 或 3.12**。网页服务只用 Python 标准库，无需安装额外依赖。启动前，给运行服务的进程设置环境变量 `DEEPSEEK_API_KEY`。公开版不会自动读取 .env 文件。
3. 在这个文件夹里打开终端，运行下面的命令。Windows 用户也可以双击 `启动智囊团.cmd`，请确保启动器能找到 Python 和所需的环境变量。

~~~sh
python -B -X utf8 server.py
~~~

打开 [http://127.0.0.1:18774/](http://127.0.0.1:18774/)。使用期间保持终端开启。用完先结束会议，再回到终端按 **Ctrl+C** 停止服务。

## 第一次开会

1. 点「新议题」，写下你的问题、已经知道的事实和不能妥协的条件。
2. 推荐先选「DeepSeek → 均衡」。Pro 和 Flash 会各自回答，首轮提交前互相看不到答案。
3. 点「预估并确认」，核对参会成员、预计费用和调用次数，再决定是否开始。
4. 看到「等你继续」时，可以插话、点名或再开几轮。想让大家挑战假设、组合新方案，就打开「头脑风暴」。
5. 打开会议秘书，点击重点查看原话。点击头像，还能按时间查看这位成员说过什么。结束会议时可以写下自己的决定，Markdown 报告会保存在本机 `reports/` 目录。

## 怎么选参会成员？

| 组合 | 讨论方式 |
| --- | --- |
| 节省 | Flash 独自提方案、找问题、再修改。 |
| 均衡 | Pro 和 Flash 先各自作答，再由 Flash 在隐藏发言人姓名的情况下复核观点。 |
| 深度 | Pro 和 Flash 先独立作答，再用更多轮次互相追问。 |
| 三人组 | Pro、Flash 加上通过 Antigravity 参会的 Gemini Neon。 |
| 四人组 | 三人组再加一位通过 ChatGPT 登录的 Codex。 |

<a id="setup"></a>

<details>
<summary>展开查看 Windows x64 上的 Neon 和 Codex 配置</summary>

**Gemini Neon**　使用 [Google 官方 Antigravity CLI](https://antigravity.google/docs/getting-started/?tab=cli)，将对应版本放在 `reports/antigravity/1.6.1/agy.exe`。用个人 Google 账号登录，确认拥有 AI Pro 套餐，将默认模型设为 Gemini Neon High。在项目目录执行一次下面的命令，绑定当前账号。

~~~sh
python -B -X utf8 -c "import antigravity_client as a; a.pin_account()"
~~~

围桌在本地保存加盐后的账号摘要，校验 CLI 文件，并禁用额外 Google 积分。即使 Neon 未能回答，已经发出的 DeepSeek 请求仍可能计费。

**Codex**　当前适配 Windows 用户目录下官方 npm 版 Codex CLI 0.178.0。使用 ChatGPT 登录后，在「成员中心 → 检查登录」核对。每次发言会开启独立临时会话。围桌无法查询你的积分余额。[套餐用尽后可能自动消耗已有积分](https://help.openai.com/en/articles/12642688)。请在确认没有可用额外积分、且已关闭自动充值后再选四人组。

</details>

## 费用和隐私

- **本机保存**　报告和恢复进度以明文保存在 `reports/`。请勿把服务暴露到公网，也不要把密钥放进议题或材料。
- **正式讨论会联网**　参会服务商会收到问题、相关材料、插话和需要共享的讨论内容。开启检索还会发送搜索词。暂停会阻止新请求，已经发出的请求仍可能完成并计费。
- **预算怎么扣**　每场的应用内估算上限为 1 元。模型成功回复并提供完整用量后，围桌会释放多余预留。失败或用量不明时保留原额。Google 和 ChatGPT 的用量另计。如果剩余预算不足以发出下一次请求，会议会提前结束。实际费用以服务商账单为准。

## 多个 AI 一起讨论，真的更好吗？

你可以先把同一道题交给一个强模型，再看看围桌有没有发现一个你漏掉的条件、改变你下一步的行动，以及多花了多少阅读时间。运行 `python benchmark.py` 可以预览项目自带的对照实验，默认不会发送请求。

[示例](EXAMPLE.md) · [详细使用与测试指南](https://github.com/tsaosan14-spec/ai-meeting-room/blob/a7df739218f479f3b49d96cb827d470467c47253/README.md) · [安全说明](SECURITY.md) · [参与开发](CONTRIBUTING.md) · [MIT 许可证](LICENSE)
