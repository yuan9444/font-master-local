# 素材 / 字体台账本地单机工具

把飞书多维表格（素材栏、店铺登记、字体登记）的存量数据迁移到本地 SQLite，保留「自动写标签」能力：
- **字体语种**：本地 fontTools 解析 cmap 字符集，离线免费判定；
- **素材元素标签**：可插拔视觉模型（默认火山方舟豆包视觉），看图回填元素标签，按量计费。

> 本地单机运行，不依赖豆包是否打开；代码可推送到 GitHub，数据库与附件缓存不入库。

## 目录结构

```
design-assets-manager/
├── config.example.json      # 配置模板（复制为 config.json 后填 Key）
├── requirements.txt
├── data/
│   ├── assets.db            # SQLite 数据库（gitignore，不入库）
│   └── seed/element_tags.json  # 元素标签种子词表
├── assets/cache/            # 附件按需缓存（gitignore，不入库）
└── src/
    ├── db.py                # SQLite 连接与建表
    ├── migrate.py           # 飞书存量文字数据迁移
    ├── feishu_client.py     # lark-cli 读取与附件按需下载
    ├── lang_detect.py       # 本地语种 cmap 检测
    ├── tagger/
    │   ├── base.py          # 视觉模型 Provider 抽象
    │   ├── doubao_vision.py # 火山方舟豆包视觉实现
    │   └── material_tagger.py# 素材标签批量回填
    └── cli.py               # 命令行入口
```

## 安装

要求 Python 3.13。

```bash
pip install -r requirements.txt
```

## 配置

1. 复制模板：`cp config.example.json config.json`（Windows 用复制）；
2. `config.json` 中：
   - `lark_cli`：本机 lark-cli 路径；
   - `ark.api_key`：火山方舟 API Key（视觉模型用；不填时语种检测与迁移不受影响，仅素材看图标签不可用）；
   - `ark.model`：视觉模型 ID，默认 `doubao-seed-1-6-vision-250815`；
   - `allow_new_tags`：`false` 表示模型识别出的标签只保留词表内已有项，`true` 则允许新标签入字典。

## 使用命令

在项目根目录执行（Windows 需设 `PYTHONPATH=.`）：

```bash
# 从飞书迁移存量文字数据到 SQLite（幂等，可重复跑；本地有未回写改动的记录不会被覆盖）
python -m src.cli migrate

# 检测未标语种的字体（本地离线，按需下载字体到缓存）
python -m src.cli lang-detect
python -m src.cli lang-detect --limit 10

# 视觉模型给未打标签素材回填元素标签
python -m src.cli tag            # 正式回填
python -m src.cli tag --dry      # 预检，只看不写
python -m src.cli tag --limit 5

# 本地修改（先改本地数据库，标脏，不直接动飞书）
python -m src.cli tag-set <record_id> --tags 小猫,蛋糕
python -m src.cli lang-set <record_id> --langs 英文,日文

# 把本地改动回写飞书，成功后清脏标记
python -m src.cli push

# 查询
python -m src.cli list materials --q 关键词
python -m src.cli list fonts
python -m src.cli list shops
python -m src.cli show <record_id>
```

## 双向同步与定时

- **方向**：飞书 → 本地用 `migrate`；本地 → 飞书用 `push`。本地改动先落 SQLite、标脏，`push` 时才写回飞书。
- **一轮闭环**（拉新数据 → 语种检测 → 看图打标 → 回写飞书）：
  ```bash
  python -m src.sync_loop --once     # 跑一轮退出
  python -m src.sync_loop            # 常驻循环，间隔读 config.json 的 sync_interval（分钟）
  ```
- **定时半自动**：可挂豆包本地定时任务按间隔跑 `--once`；本机开机、豆包桌面端在线时生效。独立 Windows 计划任务若拿不到 lark-cli 登录态，会同步失败，以豆包定时任务为准。
- 闭环单步失败（如未填模型 Key）不中断其他步骤，结果写入 `data/sync.log`。

## 数据与附件策略

- **文字 / 数值 / 日期 / 选项 / 关联**：直接落 SQLite；
- **附件（图片、字体、凭证）**：不批量下载、不进数据库，仅存元数据（file_token / 文件名 / 大小）；
- **按需缓存**：语种检测、看图打标、查看时才把对应附件下载到 `assets/cache/`，并回填本地路径；未缓存的图片在 `show` 中显示「未缓存，需要时下载」；
- **派生字段**：店铺素材数、消费合计按关联关系本地重算；登记状态保留飞书公式快照。

## 成本

- 数据库、迁移、语种检测：**免费**（本地运行，无服务器）；
- 素材看图标签：仅视觉模型 API 按量计费。一张图约 1000 token 输入 + 百来 token 输出，单张约 2 厘；存量 490 张一次性批量跑约 1～2 元，后续每百张约 0.2～0.4 元；新账号常有免费 token 额度。

## 推送到 GitHub

```bash
git init
git add .
git commit -m "init: 本地素材/字体台账工具"
git remote add origin <你的仓库地址>
git push -u origin main
```

`config.json`、`data/*.db`、`assets/cache/` 已在 `.gitignore` 中，不会被提交。

## 后续可扩展

- 本地图形界面（表格浏览 / 图片预览 / 手动改标签）；
- 新增素材后一键增量迁移 + 自动语种检测 + 看图打标；
- 接入其他视觉模型 Provider（实现 `tagger/base.py` 抽象即可）。
