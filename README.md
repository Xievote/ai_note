# AI 笔记 · 带 AI 总结的蓝白笔记软件

一个**本地可运行**的全栈笔记应用：三层目录 + 富文本笔记 + 随记 + 多模型 AI 总结 + Word 导出。

> **双击 `启动笔记.vbs` 即可启动独立桌面软件** —— 原生 Win32 应用窗口（系统 WebView2 内核渲染），不启动 Edge/Chrome 浏览器，也不用敲命令、手动起服务或打开浏览器；本地服务仅监听 `127.0.0.1` 且带一次性令牌，**直接用浏览器访问 localhost 会被拒绝**。关闭窗口后应用转入**后台常驻**，右下角托盘图标：左键单击重新显示窗口，右键菜单「打开笔记 / 退出」。原有笔记功能与数据保存方式完全不变。

后端 Python / FastAPI，前端原生 HTML/CSS/JS（免构建，不需要 Node.js 参与运行），数据库默认 SQLite（零配置），一行配置即可切到 PostgreSQL / MySQL。

---

## 一、已实现功能

| 模块 | 能力 |
|---|---|
| 目录管理 | 树形目录，**最多三层**（创建/移动/改名/删除均做层级校验）；删除目录时其下笔记自动降级为随记，不丢数据 |
| 笔记 | 富文本：文字、**字号 4 档**、粗体/斜体/下划线、列表、**插入图片**；创建 / 编辑 / 删除 / 搜索 / 跨目录移动 |
| 随记 | 独立入口，所有 `directory_id IS NULL` 的笔记统一在此展示；可一键把随记归入任意目录 |
| AI 总结 | 手动总结（最近 1/7/30 天或自定义范围，**≤30 天强校验**）；结果落库可查历史，可存为新笔记或导出 Word |
| 结果去向 | 一键**生成新笔记**（可选目录）、一键**导出 Word .docx** |
| 设置页 | 自行填写 API Key，支持 OpenAI / Gemini / DeepSeek / Qwen；可自定义 Base URL（代理/中转）与模型名；「测试连接」「清除密钥」；列表脱敏显示 |
| 界面 | 蓝白主题、`backdrop-filter` 毛玻璃、卡片式布局、Toast 提示、响应式 |

---

## 二、环境说明

本机实测：Python 3.13.14 ✅、PHP 7.3.4 ✅、pip 26.1.2 ✅；**FastAPI/SQLAlchemy/python-docx/requests 等原本一个都没装**，已在项目内独立 `.venv` 安装完毕（不污染全局 Python）。前端无需 Node.js 构建（仓库里虽有 node，仅用于可选的 `node --check` 语法检查）。

已安装依赖（`backend/requirements.txt`）：

```
fastapi>=0.115,<1.0      uvicorn>=0.30,<1.0     SQLAlchemy>=2.0.30,<3.0
pydantic>=2.9,<3.0       python-docx>=1.1,<2.0  requests>=2.31,<3.0
python-multipart>=0.0.9
```

> 只有切到 PostgreSQL / MySQL 时才需要额外安装 `psycopg2-binary` / `pymysql` 并启动对应服务，默认 SQLite 不需要。

**独立桌面形态**：`launcher.py` 用 `pywebview` 创建原生 Win32 窗口，界面由 Windows 自带的 **WebView2 Runtime** 渲染（只用渲染内核，不启动浏览器进程），托盘与窗口图标由标准库 ctypes 绘制/设置。依赖 `pywebview` + `pythonnet`（已装在项目 `.venv`，不污染全局），WebView2 Runtime 为 Win10/11 系统自带；不需要 Electron / PyInstaller / Node.js，也不用重新打包。

---

## 三、快速开始：双击即用（推荐）

**不用敲命令、不用手动起服务、不用打开浏览器。** 双击项目根目录的 **`启动笔记.vbs`**（唯一入口），直接弹出 1024×688 的原生桌面窗口（较原先 1280×860 长、宽各缩减 1/5）。想再调大小，改 `launcher.py` 顶部的 `WINDOW_W / WINDOW_H` 即可。

> 注意：尺寸按逻辑像素计算，系统缩放 125% 时实际显示为 1280×860 物理像素。原先 1280×860 会被放大到 1600×1075，几乎占满 1080p 屏幕，这就是首次启动「窗口太大」的原因。

启动器 `launcher.py` 自动完成 4 步：

1. **找服务**：若已有本应用服务在跑则复用，否则在后台线程启动 FastAPI/uvicorn（仅监听 `127.0.0.1`，端口从 8000 起自动避让占用）
2. **发令牌**：生成一次性访问令牌注入后端并写入本机 `.app-token`；后端守卫拒绝所有不带令牌的请求，因此**浏览器敲 `http://127.0.0.1:8000` 只会得到 403**，界面只能由桌面窗口访问
3. **开桌面窗口**：用 pywebview 创建原生 Win32 窗口（WebView2 渲染），标题「AI 笔记」，自有窗口/任务栏图标，无地址栏、无标签栏、无浏览器菜单。窗口底色 `#F5F9FF`、标题栏 `#2F6BFF`，与软件蓝白主题一致 —— 系统开启深色主题时 pywebview 会把标题栏染成黑色（原来的「顶部黑边」），启动器在窗口显示后强制覆盖为软件主蓝并配白色标题文字；不支持染色的系统自动降级为浅色标题栏，不再是黑边。系统主题在运行中被切换时也会自动重新覆盖
4. **后台常驻**：关闭窗口 → 窗口隐藏、进程不退出，右下角托盘图标保留；左键单击显示窗口，右键菜单「打开笔记 / 退出」，点「退出」才停止服务

> 首次运行会在项目目录生成 `launcher.log`（启动日志）、`app.ico`（托盘/窗口图标）和 `.app-token`（本机令牌）。三者可删除，笔记数据保存在 `backend/ai_notes.db`，不受影响。托盘不可用时自动降级为普通桌面窗口（点 X 直接退出），并写入日志。

**想要桌面图标**：右键 `启动笔记.vbs` → 发送到 → 桌面快捷方式，以后双击桌面图标即可；也可在快捷方式属性里把图标换成 `app.ico`。

### 自检与排障（可选，仅排查时使用）

```bat
cd D:\code\AI_Notebook\note_wb\ai-notes
backend\.venv\Scripts\python.exe launcher.py --smoke
```

`--smoke` 不弹窗口，会依次检查：服务健康、首页、CSS/JS 静态资源、应用图标、既有数据是否保留、以及**新建 → 编辑 → 查看 → 随记可见 → 清理**的完整笔记往返；全部通过返回退出码 0，并写入 `launcher.log`。排障看日志即可，项目只保留一个双击入口。

| 参数 | 作用 |
|---|---|
| 无参数 | 正常双击行为：起服务 + 开原生桌面窗口 + 关窗转后台（托盘常驻） |
| `--smoke` | 无窗口自检，验证功能与数据，返回 0/1 |
| `--no-window` | 只起服务不开窗口（接口调试用），Ctrl+C 结束 |

改端口：设置环境变量 `AI_NOTES_PORT=8080` 后再双击启动器即可。

### 旧命令行方式（保留，非必需）

```bash
cd D:/code/AI_Notebook/note_wb/ai-notes/backend
.venv/Scripts/python.exe run.py     # 仅启动服务；此方式不注入令牌，仅供本机接口排障
```

> 正常使用时请用 `启动笔记.vbs`：只有桌面启动器会创建应用窗口并启用「仅桌面可访问」守卫。

首次部署 / 重建环境（已完成，一般可跳过）：

```bash
cd D:/code/AI_Notebook/note_wb/ai-notes/backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

---

## 四、项目结构

```
ai-notes/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口：路由注册、静态托管
│   │   ├── config.py            # DATABASE_URL / 上传目录 / 安全阀常量
│   │   ├── database.py          # SQLAlchemy engine + Session + 建表
│   │   ├── models.py            # 4 张表 ORM
│   │   ├── schemas.py           # Pydantic 请求/响应（含 ≤30 天校验）
│   │   ├── routers/
│   │   │   ├── directories.py   # 目录树 CRUD + 三层校验
│   │   │   ├── notes.py         # 笔记 CRUD / 搜索 / 移动
│   │   │   ├── memos.py         # 随记入口
│   │   │   ├── settings.py      # API Key + 连通性测试
│   │   │   ├── summarize.py     # 总结 / 历史 / 存为笔记 / 导出 Word
│   │   │   └── upload.py        # 图片上传（白名单 + UUID 重命名）
│   │   ├── services/
│   │   │   ├── llm.py           # 四家模型统一适配（仅 requests）
│   │   │   ├── summarizer.py    # 范围聚合 → Prompt → 落库
│   │   │   ├── exporter.py      # python-docx 导出
│   │   └── utils/html.py        # 标准库 HTML↔纯文本、Markdown→HTML
│   ├── uploads/                 # 笔记图片（UUID 命名）
│   ├── .venv/                   # 独立虚拟环境
│   ├── ai_notes.db              # SQLite 数据库（自动生成）
│   ├── requirements.txt
│   ├── .env.example
│   └── run.py                   # 仅启动服务（旧命令行方式 / 排障）
├── frontend/
│   ├── index.html               # 单页：目录树 / 笔记列表 / 3 个弹层
│   ├── css/style.css            # 蓝白变量 + 毛玻璃
│   ├── js/app.js                # fetch + contenteditable 富文本
│   └── favicon.ico              # 站点图标
├── launcher.py                  # 桌面启动器：服务 + 原生窗口 + 托盘 + 访问守卫
├── 启动笔记.vbs                 # 【唯一入口】双击启动（无黑窗）
├── app.ico                      # 运行时生成：托盘 / 窗口图标
├── launcher.log                 # 运行时生成：启动日志
├── .app-token                   # 运行时生成：本机一次性访问令牌
└── README.md
```

---

## 五、数据库设计

SQLAlchemy 同一套模型兼容 SQLite / PostgreSQL / MySQL；下表为等价 DDL 说明。

**directories（目录，最多三层）**

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| name | VARCHAR(120) | 目录名 |
| parent_id | INTEGER FK→directories.id | 自关联，NULL 为一级 |
| level | SMALLINT CHECK 1..3 | 层级，由后端维护 |
| sort_order | INTEGER | 排序 |
| created_at / updated_at | TIMESTAMP | |

**notes（笔记；`directory_id IS NULL` 即随记）**

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| title | VARCHAR(255) | |
| content | TEXT | 富文本 HTML（含 `<img>`、`<font size>`） |
| plain_text | TEXT | 后端自动剥离标签后的纯文本，**AI 总结只读它**，避免 base64 图片撑爆 Prompt |
| directory_id | INTEGER FK→directories.id | `ON DELETE SET NULL`：删目录不删笔记 |
| created_at / updated_at | TIMESTAMP | 总结按 `updated_at` 圈定范围 |

**summaries（总结历史）**：`range_start / range_end / note_count / provider / model / content / auto_generated / created_at`

**settings（键值设置）**：`key VARCHAR(80) PK / value TEXT / updated_at`，保存 `llm.provider`、`llm.api_key`、`llm.base_url`、`llm.model`。

索引：`idx_dir_parent`、`idx_notes_dir`、`idx_notes_updated`。

### 切换到 PostgreSQL / MySQL

```bash
# PostgreSQL
.venv/Scripts/python.exe -m pip install psycopg2-binary
set DATABASE_URL=postgresql+psycopg2://user:password@127.0.0.1:5432/ai_notes

# MySQL（需先 CREATE DATABASE ai_notes CHARACTER SET utf8mb4）
.venv/Scripts/python.exe -m pip install pymysql
set DATABASE_URL=mysql+pymysql://user:password@127.0.0.1:3306/ai_notes?charset=utf8mb4

.venv/Scripts/python.exe run.py     # 启动时自动建表，ORM 代码无需改动
```

也可把变量写进 `backend/.env.example` 复制出的 `.env` 手工 `set`，或在系统环境变量里配置。

---

## 六、API 一览

| 方法 | 路径 | 用途 |
|---|---|---|
| GET / POST | `/api/directories` | 目录树 / 新建（校验 parent.level < 3） |
| PUT / DELETE | `/api/directories/{id}` | 改名 / 删除（笔记降级随记） |
| PATCH | `/api/directories/{id}/move` | 移动目录（校验循环 + 子树深度不超三层） |
| GET / POST | `/api/notes` | 笔记列表（支持 `directory_id` / `keyword`）/ 新建 |
| GET / PUT / DELETE | `/api/notes/{id}` | 详情 / 编辑 / 删除 |
| PATCH | `/api/notes/{id}/move` | 移动笔记（`{"directory_id": null}` = 转为随记） |
| GET / POST | `/api/memos` | 随记列表 / 快速记录 |
| POST | `/api/upload` | 图片上传，返回 `{"url": "/uploads/xxx.png"}` |
| GET / PUT | `/api/settings` | 读取（Key 脱敏）/ 保存 |
| POST | `/api/settings/test` | 测试 API 连通性 |
| POST | `/api/summaries` | 手动总结 `{"start":"2026-11-01","end":"2026-11-26"}` |
| GET | `/api/summaries` | 历史列表 |
| POST | `/api/summaries/{id}/save-as-note` | 生成新笔记 |
| GET | `/api/summaries/{id}/export` | 下载 Word |
| GET | `/api/health` | 健康检查 |

---

## 七、AI 配置与总结说明

在「设置」页选择服务商并填入自己的 Key（**代码里没有任何硬编码密钥**，Key 只存本机数据库，读取接口一律返回 `sk-****7890` 形式的脱敏值）。四家默认端点：

| 服务商 | Base URL | 默认模型 | 协议 |
|---|---|---|---|
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | OpenAI Chat Completions |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | OpenAI 兼容 |
| Qwen | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | OpenAI 兼容 |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.0-flash` | OpenAI 兼容层；失败自动降级到原生 `generateContent` |

- 若走**代理/中转**，把 Base URL 改成你的中转地址即可（例如 `http://127.0.0.1:7890/v1`），Key 用中转方的。
- 总结范围按笔记 `updated_at` 圈定，**最多 30 天**，结束日期不能晚于今天；单篇正文截断 2000 字、整次 Prompt 上限 30000 字，防止超长。
- **手动**：AI 总结弹层选范围 → 立即总结 → 存为新笔记 / 导出 Word。

> ⚠️ 本机检测到系统代理，但当前代理连接外部 API 返回 502。若「测试连接」失败，请先确认代理可用，或改用能直连的服务商 / 中转地址。未配置 Key 时点总结会给出明确提示，不会静默失败。

---

## 八、使用小例子

1. 左侧 `＋` 建「工作」→ 悬停目录点 `＋` 建「项目A」→ 再建「周报」（第三层，鼠标悬停时不再出现 `＋`）。
2. 点「周报」→ 右上「新建笔记」→ 输入正文，选中文字在工具栏选「大」改字号，点 🖼 上传截图 → 保存。
3. 写随记：右上「写随记」，它出现在「随记」模块；打开后把「归入目录」下拉选成「项目A」即完成整理。
4. 点「AI 总结」→ 最近 7 天 → 立即总结 → 「导出 Word」得到 `.docx`，或「存为新笔记」归档到某目录。

---

## 九、已知限制

- 单机本地应用，无多用户 / 登录；API Key 明文存于本机数据库（读取脱敏），请勿把数据库文件外传。
- 富文本基于 `contenteditable` + `execCommand`，满足文字/图片/字号需求，但不做协同编辑与版本历史。
- 图片存本地 `backend/uploads/`，单张上限 8 MB；切库后需自行迁移该目录。
- 原生窗口依赖 Windows 自带的 **WebView2 Runtime**（Win10/11 随 Edge 提供）；若系统确实缺失，需安装「Microsoft Edge WebView2 Runtime」。Python 侧依赖 `pywebview` + `pythonnet`，已列在 `backend/requirements.txt`。
- 「仅桌面窗口可访问」由一次性令牌 + 同源 Cookie 实现，用于避免绕过桌面窗口使用；它不是账号鉴权，服务也只绑定 `127.0.0.1`，不对公网暴露。
- 托盘图标依赖 Windows 外壳（Win32 Shell_NotifyIcon）；关闭窗口后应用在后台常驻，通过托盘右键「退出」结束。若托盘注册失败会降级为普通窗口（点 X 退出）并写入 `launcher.log`。
- 导出 Word 由 WebView2 走系统下载流程，文件保存到默认下载目录。
