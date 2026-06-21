# AI 智能题库匹配系统

提交题目文本（OCR 截图或网页 JS 提取），后端在 xlsx 题库中模糊匹配，返回选项和正确答案。支持选项乱序自动重映射。

---

## 快速开始

```bash
cd ai-qa-system
pip install -r backend/requirements.txt
python run.py --init    # 生成示例题库（首次）
python run.py           # 启动服务，默认 http://localhost:8000
```

打开 `http://localhost:8000` 使用 Web 界面，或 `http://localhost:8000/docs` 查看 API 文档。

---

## 项目结构

```
ai-qa-system/
├── backend/
│   ├── main.py              # FastAPI 应用
│   ├── models.py            # Pydantic 数据模型
│   ├── matcher.py           # rapidfuzz 模糊匹配 + 乱序重映射
│   ├── loader.py            # xlsx 题库加载（智能列名识别）
│   ├── ocr_cleaner.py       # OCR 噪声清洗 + 选项提取
│   ├── converter.py         # 单列 xlsx → 结构化转换
│   └── requirements.txt
├── frontend/
│   └── index.html           # Web 管理界面
├── data/
│   └── question_bank.xlsx   # 题库文件
├── run.py                   # 一键启动
└── README.md
```

---

## 题库格式

xlsx 文件，列名智能识别（不强制要求精确列名），基本格式：

| 题型 | 题目 | 选项A | 选项B | 选项C | 选项D | 选项E | 选项F | 选项G | 答案 |
|------|------|-------|-------|-------|-------|-------|-------|-------|------|
| 单选 | ... | ... | ... | ... | ... | | | | A |
| 多选 | ... | ... | ... | ... | ... | ... | | | ABD |

- 必填列：**题目**、**答案**
- 选填：题型（单选/多选/判断）、选项 A-G
- 支持列名别名：`题目=问题=question`、`答案=正确答案=answer` 等

### 单列格式转换

如果题库是一行一个单元格的原始格式，先转换：

```bash
python run.py --convert 原始题库.xlsx
```

---

## API 接口

### `POST /api/match` — OCR 文本匹配

```json
// 请求
{"question": "OCR 识别的问题文本（可含噪声）"}

// 响应（成功）
{
  "success": 1,
  "matched_question": "题库中的原始题目",
  "question_type": "单选",
  "option_a": "选项内容",
  ...
  "answer": "C",
  "remapped_answer": "A",           // 屏幕上的答案（有乱序时），null 表示未重映射
  "screen_options": "A→C,B→D,...",  // 映射关系
  "similarity": 93.9
}
```

### `POST /api/match-web` — 网页 JS 精准提取

接收 `<<OPTIONS>>` 标记的结构化文本，跳过 OCR 清洗。快捷指令 JS 脚本专用。

```json
{"question": "题目文本\\n<<OPTIONS>>\\nA、选项1\\nB、选项2\\n..."}
```

### `POST /api/upload-bank`

上传 xlsx 文件，自动检测格式并加载。Web 界面「题库管理」支持。

### `GET /api/bank-info` `GET /api/logs` `GET /api/health` `GET /api/questions`

---

## iPhone 快捷指令

两种方式，建议都建：

| 方式 | 触发 | 精度 | 接口 | 适合 |
|------|------|------|------|------|
| 网页 JS 提取 | Safari → 分享 → 指令 | 100% | `/api/match-web` | 精准答题 |
| 截屏 OCR | 轻点背面 / 截屏分享 | 有误差 | `/api/match` | 快速刷题 |

---

### 方式一：网页 JS 精准提取

必须在 **Safari 分享菜单**触发。建行答题页专用（`.practiceing .questionBank .questions`）。

**快捷指令设置：**
1. 新建快捷指令 → ⓘ → 打开「在共享表单中显示」→ 只勾「Safari 网页」
2. 添加操作「在网页上运行 JavaScript」→ 点开操作 → **输入**选「快捷指令输入」→ 贴脚本：

```javascript
var q = document.querySelector('.questions') || document.querySelector('.questionBank .questions');
if (!q) { completion('未找到题目'); }

var spans = q.querySelectorAll('.title span');
var text = spans.length > 1 ? spans[1].textContent.trim() : spans[0].textContent.trim();

var parts = [];
var lis = q.querySelectorAll('.answer ul li');
for (var i = 0; i < lis.length; i++) {
  var em = lis[i].querySelector('em');
  var sp = lis[i].querySelector('span');
  if (em && sp) parts.push(em.textContent.trim() + '、' + sp.textContent.trim());
}

completion(text + '\n<<OPTIONS>>\n' + parts.join('\n'));
```

3. 添加「获取 URL 内容」→ 方法 **POST** → URL `http://你的IP:8000/api/match-web` → 请求体 JSON：`{"question":"①的结果"}`
4. 添加「获取词典值」→ 键 `success`
5. 添加「如果」→ success **是** 1
   - 是：获取 `remapped_answer` → 如果有值显示它，否则显示 `answer`
   - 否：显示提醒「未匹配」

---

### 方式二：截屏 OCR

可以**轻点背面**触发（设置 → 辅助功能 → 触控 → 轻点背面 → 轻点两下 → 选此指令），答题时盲操。

**快捷指令设置：**

| # | 操作 | 配置 |
|---|------|------|
| ① | 截屏 | |
| ② | 从图像中提取文本 | 输入选① |
| ③ | 获取 URL 内容 POST | URL: `http://你的IP:8000/api/match`，Body: `{"question":"②的结果"}` |
| ④ | 获取词典值 → `success` | |
| ⑤ | 获取词典值 → `answer` | |
| ⑥ | 获取词典值 → `remapped_answer` | |
| ⑦ | 如果 success 是 1 | remapped_answer 有值 → 显示 / 否则显示 answer |
| ⑧ | 否则 | 显示「未匹配」 |

---

### 快捷指令公共设置

- ⓘ → 打开「在共享表单中显示」→ 勾选相应类型
- 网页 JS 版必须从 **Safari → 分享** 触发，不能点 ▶
- 「在网页上运行 JavaScript」的**输入**必须选「快捷指令输入」，否则连不上线
- Mac Safari：偏好设置 → 高级 → 勾「允许 Apple 事件中的 JavaScript」

---

## 匹配策略

```
输入文本
    ↓
OCR清洗：去题号、UI噪声、选项分离（match-web 跳过此步）
    ↓
两阶段匹配：
  1. 粗筛：partial_ratio（中文友好，容忍标点/空白差异）
  2. 精排：partial_ratio×0.5 + ratio×0.3 + token_sort_ratio×0.2
    ↓
阈值 ≥ 70% → 返回结果 / < 70% → 返回候选
    ↓
选项重映射：屏幕选项 vs 题库选项 → 乱序自动适配
```

---

## 启动参数

```bash
python run.py --port 8080    # 指定端口
python run.py --reload       # 开发模式（热重载）
python run.py --init         # 生成示例题库
python run.py --convert xxx.xlsx  # 转换单列题库
```
