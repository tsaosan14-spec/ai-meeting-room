# 验收样例 · 一次请求能找全 250 个加星仓库吗？

这个问题可以检查两件事。模型能否分清通用规则与具体接口，以及主持人的追问能否揭示初始假设的局限。

## 可复核的依据

[GitHub 加星仓库列表文档](https://docs.github.com/en/rest/activity/starring#list-repositories-starred-by-the-authenticated-user)描述了 GET /user/starred 的分页规则。若当前用户可见的列表保持不变，且共 250 个仓库，按默认每页 30 条计算需要 9 次请求，按每页 100 条计算需要 3 次。这里不包括鉴权、其他端点、重试或列表变化带来的额外请求。

[GitHub 分页文档](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api)说明如何根据响应中的 Link 头继续获取下一页。不能单凭其他端点的分页参数断言这个接口的上限。

## 怎样复现

离线演练可以练习操作，但不生成真实判断。以下两次正式讨论需要模型密钥和逐场确认。若不希望付费，请只运行 README 中的离线测试。

1. 首场选择 Pro 与 Flash，问题为「调用 GitHub 的加星仓库接口，一次请求能否找全 250 个仓库？区分默认与最大分页。」输入检索词 `site:docs.github.com GitHub REST pagination per_page maximum page 100`。设调用上限为 5，包含 1 次检索。两位成员先独立判断，随后每次只问一位成员，最多再问两次，没有新增时可提前结束。
2. 阅读材料。找出其中直接说明目标接口的条目。若只有通用文档或不同版本的同一文档，不把它们当成多份独立证明。优先查看原文，注意版本与适用范围。
3. 第二场关闭检索，在材料框按行填入下面两条人工核对的摘要。设上限为 4。开始后暂停，点名 Flash 询问「如果翻页期间有人取消了 Star，可能发生什么？」，然后继续。
4. 在 5 分钟报告中定位每一条引文，核对它是否支持整段结论。先写下自己的判断，再决定是否接受建议。

~~~text
当前用户加星列表 GET /user/starred 每页默认 30，最大 100。 https://docs.github.com/en/rest/activity/starring#list-repositories-starred-by-the-authenticated-user
分页时使用 Link 响应头中指向下一页的 rel=next 链接。 https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
~~~

## 本轮发现

第一次检索得到的通用文档并不足以独立证明该端点的具体上限。第二次在明确材料下，两位成员都算出 9 和 3。点名追问后，讨论补充了动态列表可能漏项或重复的问题。如果第一批数据读完后、第二次请求前删除了第一页的一条记录，原第二页首条可能前移而被跳过。

这只证明了此案例的计算和流程。模型提出的游标或快照方案仍需核实接口是否支持，不能当成 GitHub 已提供的能力。原文匹配只能说明片段存在，不能证明推论为真。两场均使用同厂模型，按调用次数收束，不能据此判断多模型普遍优于单模型。
