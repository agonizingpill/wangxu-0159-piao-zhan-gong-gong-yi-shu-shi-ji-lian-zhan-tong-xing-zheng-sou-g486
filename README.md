# 票展 · 公共艺术市集联展通行证搜索

公共艺术周各工作室独立设展并发行联展入场产品。观众选定希望参观的展点和时间段，服务核对营业时间、联展票允许的展点以及余票，避免单一展点撤展后仍把旧套票推荐给观众。

## 启动

```sh
python3 -m app demo
python3 -m unittest -q
docker compose up --build --wait
```

API 默认监听 `127.0.0.1:19918`。本地 CLI 操作通过 `python3 -m app commands --role operator` 查看。
服务端使用 Python 3.11.2 标准库。SQLite 持久化、HTTP 调用、权限及备份流程见 [运行文档](docs/operating.md)。
演示账号及登录方式见 [角色说明](docs/roles.md)。

## 业务记录

- **公共艺术周展期**。展期首尾日期均含，撤展后一切子展点失效。写入 `publish-fair`，查询 `list-fairs`，操作 `cancel-fair`, `active-fairs`。
- **联合展点**。展点属于一届艺术周，撤展立即去除其参加资格。写入 `add-venue`，查询 `list-venues`，操作 `withdraw-venue`, `participating-venues`。
- **开放时段**。营业窗区间并集覆盖整个查询时段，空档不允许跨越。写入 `publish-hours`，查询 `list-hours`，操作 `close-hours`。
- **联展票产品**。票产品显式登记适用展点集合及余票，更新库存需当前版本。写入 `register-pass`，查询 `list-bundles`，操作 `update-pass-stock`。
- **访展选择请求**。按所有目标展点营业窗及产品覆盖集过滤，最少多余展点和价格优先。写入 `find-pass-request`，查询 `list-search`，操作 `search-passes`。

## CLI 示例

```sh
python3 -m app seed
python3 -m app call search-passes --role viewer --body '{"record_id": "Q1"}'
python3 -m app call withdraw-venue --role admin --body '{"record_id": "V2", "expected": 1}'
python3 -m app call search-passes --role viewer --body '{"record_id": "Q1"}'
```

示例记录和验证命令在 `fixtures/`、`tests/`。授权边界和动作返回的记录版次均可从 HTTP 响应核查。
