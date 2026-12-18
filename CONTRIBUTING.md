# 参与开发

使用 Python 3.11 或 3.12。离线演练不需要第三方依赖。提交前在本目录运行以下检查。

```sh
python -B -X utf8 -m unittest discover -v
node --check app.js
node test_ui.js
python -B -X utf8 package_release.py
python -B -X utf8 benchmark.py
```

测试不得依赖真实模型或密钥。新增模型时使用仿真响应覆盖超时、拒绝、空结果、用量缺失和预算耗尽。变更独立评估流程时应验证成员上下文、群聊、导出和摘要均无法提前获知其他人的首轮观点。

提交说明应交代对用户判断的影响、验证方法和已知局限。不要附带个人输入或真实请求转储。


## 发布检查

1. 在上述检查全部通过后，解压 weizhuo-v1.0.0-*.zip 到新目录。只使用解压后的 weizhuo 目录作为公开仓库根目录。确保包含 .github、.gitignore、.gitattributes 和 LICENSE。
2. 人工检查文件列表、历史和待提交差异，确认没有本地启动配置、私人素材、报告、密钥或日志。自动扫描只能识别部分格式。
3. 在解压目录重复离线检查，核对两份包的 SHA-256 完全一致。Windows 使用 Get-FileHash，Linux 使用 sha256sum。使用 Python 3.11 或 3.12 运行服务，验收独立提交、暂停、点名、复评及导出。
4. 获得发布授权后再推送。等待 Windows 与 Linux 的检查通过，核对版本说明后创建同名版本标签和发布页，附源码包与完整校验值。不要在流水线中配置真实模型凭据。

## 模块依赖

正式会议由 server.py 接收指令，engine.py 管理状态转换，scheduler.py 调用 providers.py。secretary.py 只整理公开记录，storage.py 管理进度与归档，对照实验由 benchmark.py 单独启动。两条路径共用 model_client.py 中的模型标识、费率、预留公式和传输逻辑。实验的提示词、组别和预算分配只留在 benchmark.py。新增运行模块时同步更新 package_release.py 的文件清单。

test_release.py 在内存中核对发布包内容和构建一致性，并在隔离的 Python 进程中验证正式服务不依赖实验入口。测试不读取个人配置，也不访问模型接口。
