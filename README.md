# freefq-v2ray

自动抓取 [freefq.com](https://freefq.com/v2ray/) 最新一期「免费v2ray账号分享」里的节点，
保存为 `freefq-v2ray.txt`（每行一个节点链接，UTF-8）。

## 流程

1. 打开 `https://freefq.com/v2ray/`，在节点列表里找到日期最新的一篇文章
   （例如「免费v2ray账号分享2026年11月29日」），按标题里的日期比较，不依赖列表顺序。
2. 打开该文章，找到形如 `16d1da125b440055a893e442ccc960b4.htm` 的节点文件链接。
3. 抓取该文件，做 HTML→文本转换，抽出 `ss:// vmess:// vless:// trojan:// hysteria2://` 等节点，
   去重后一行一个写入 `freefq-v2ray.txt`。

只使用 Python 标准库，无需 `pip install`。

## 本地运行

```bash
python freefq_v2ray.py                 # 生成 freefq-v2ray.txt
python freefq_v2ray.py -o nodes.txt    # 自定义输出文件名
python freefq_v2ray.py --raw           # 保留整页清理后的正文，而不是只列节点
```

## GitHub Actions

工作流在 `.github/workflows/freefq-v2ray.yml`：

- 每天 01:30 UTC（北京时间 09:30）自动运行，也可以在 Actions 页面手动 `Run workflow`。
- 运行后如果 `freefq-v2ray.txt` 有变化会自动 commit + push 回仓库。
- 同时上传一份 artifact，方便直接下载。

> 首次使用需要在仓库 `Settings → Actions → General → Workflow permissions`
> 里选择 **Read and write permissions**，否则自动提交会失败。

抓取地址可以用 raw 链接直接订阅或引用：

```
https://raw.githubusercontent.com/<用户名>/<仓库名>/<分支>/freefq-v2ray.txt
```

## 注意

- 站点是 GB2312/GBK 编码，脚本做了容错解码；正文里的 `&amp;` 也会还原成 `&`。
- 站点偶尔超时或换域名，脚本内置 3 次重试并自动在 `freefq.com` / `www.freefq.com` 之间切换。
- 站点在国内网络通常直连不通，本地跑失败属于网络原因；GitHub Actions 的机器在境外，能正常访问。
- 抓下来的节点来自第三方公开分享，仅作学习测试用途，请自行判断可用性与合规性。