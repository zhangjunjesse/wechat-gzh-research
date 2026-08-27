# wechat-gzh-research

一个 [DSH (DeepSeek Harness)](https://github.com/deepseek-ai) Agent Skill：一次性完成"微信公众号内容调研"的完整 SOP。

用户只需要用自然语言描述想了解的话题（例如"搜一下关于 agent 安全的内容"），不需要自己想关键词、不需要自己判断结果好不好、不需要自己决定要不要看正文。Agent 会自己完成：

1. 识别意图
2. 生成多个候选关键词（覆盖不同角度，遵守 API 的 10 字符关键词限制）
3. 逐个关键词搜索
4. 评估结果相关性（标题/摘要/账号/热度/时效）
5. 结果不够时调整关键词重试（有轮次上限，避免无限消耗额度）
6. 去重排序，精选值得深入的候选
7. 只对精选候选抓取完整正文
8. 正文二次核实，剔除货不对板的
9. 综合产出一份可读的调研结论（含引用来源），而不是甩一堆原始数据

## 结构

- `SKILL.md` — 面向 Agent 的 SOP 说明（frontmatter 里的 `name`/`description` 决定何时被自动触发）
- `scripts/gzh_tool.py` — 底层工具，不直接面向用户。封装两个原子能力：
  - `search <关键词> [--count N]` — 关键词搜索公众号文章（标题/作者/摘要/阅读/点赞/发布时间/链接，不含正文），内部已正确实现基于 `offset` 的分页累加与去重
  - `content <workUuid>` — 按 `search` 返回的 `workUuid` 抓取单篇文章完整正文
  两者都是纯 JSON stdin/stdout，失败时输出 `{"ok": false, "error": "..."}` 并以非零码退出，方便上层 SOP 判断成败。

## 依赖

- Python 3 + [`requests`](https://pypi.org/project/requests/)
- 一个 RedFoxHub API Key（[redfox.hk](https://redfox.hk/settings/api-keys)）

## 安装

拷贝（或 `git clone`）到 `$DSH_HOME/skills/wechat-gzh-research`（即 `~/.dsh/skills/wechat-gzh-research`），DSH 会自动发现并加载。

## 配置 API Key（三选一，优先级从高到低）

```bash
python scripts/gzh_tool.py search "关键词" --api-key ak_你的密钥   # 命令行参数
export REDFOX_API_KEY=ak_你的密钥                                   # 环境变量
echo '{"api_key":"ak_你的密钥"}' > ~/.qoder/apis/redfox.json         # 配置文件
```

## 数据来源与限制

底层数据由 RedFoxHub（红狐数据）提供，覆盖**腰部以上公众号近 30 天内发布的文章**，不保证覆盖全部账号和全部历史。如需追踪某个特定公众号的全部历史文章，应使用专门的订阅类技能（如 `gzh-subscribe`），本 skill 不覆盖该场景。

## License

MIT
