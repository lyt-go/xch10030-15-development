# 文物修复保护档案系统

文物修复师、检测分析师和保护规划师共同管理可移动文物的检测评估、修复方案和预防性保护记录，核验修复效果后按年度汇总保护成果报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 文物登记 | `artifact_register` | 藏品档案 | 藏品编号、藏品名称、年代 |
| 病害评估 | `damage_assess` | 评估记录 | 关联藏品、病害类型、病害程度 |
| 材料分析 | `material_analysis` | 分析报告 | 分析样品、分析方法、成分结果 |
| 修复方案 | `restore_plan` | 方案文档 | 关联藏品、修复目标、修复工艺 |
| 修复实施 | `restore_process` | 实施记录 | 关联方案、操作步骤、使用材料 |
| 修复验收 | `restore_accept` | 验收记录 | 关联方案、验收项目、验收标准 |
| 环境监控 | `env_monitor` | 环境记录 | 监测区域、温度、湿度 |
| 虫霉防治 | `pest_control` | 防治记录 | 监测区域、虫害种类、霉变程度 |
| 展览筹划 | `exhibit_plan` | 展览项目 | 展览名称、展览主题、借展文物 |
| 外借管理 | `loan_out` | 借展档案 | 藏品编号、借用单位、借展项目 |
| 装车交接·分箱签收 | `loading_handover` | 装车交接清单 | 清单编号、车次号、运单号、承运人、箱号、分件归还号、签收状态、保管链 |
| 运输记录 | `transport_record` | 运输档案 | 运输任务、文物清单、运输方式 |
| 保险管理 | `insurance_policy` | 保单档案 | 关联文物、保险公司、保险金额 |
| 数字化项目 | `digitize_project` | 采集任务 | 关联藏品、采集方式、分辨率 |
| 技艺培训 | `skill_training` | 培训记录 | 培训主题、培训对象、培训讲师 |
| 学术成果 | `research_pub` | 研究成果 | 成果标题、研究领域、作者 |
| 年度报告 | `annual_report` | 保护年报 | 报告年份、保护项目、完成数量 |
| 设备校准 | `equipment_calib` | 计量档案 | 设备名称、设备型号、校准参数 |
| 标准管理 | `standard_reg` | 标准文献 | 标准编号、标准名称、发布机构 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 装车交接 · 分箱签收（`loading_handover`）

整车交还时按箱记录签收结果，专用页面路由 `/loading_handover`，后端专用路由注册在通用资源路由之前。

业务规则：

- 一张装车交接清单对应一个车次，箱级记录各自的签收状态、唯一**分件归还号**和保管责任链。
- 两个交接入口共用一套签收规则：`初次运单签收`（第一班持原票）与 `换车重签`（换车班次按重签交接办理）。
- 同一箱在任一入口重复扫描只认第一次有效收件（幂等），重试返回首次收件凭证，不产生第二条收件。
- 缺件箱继续挂在清单上等待补件；一件藏品所需箱全部收齐才自动结清对应的外借归还，缺箱时外借「确认归还」被拦截。
- 调换车次保留第一次装车清单的承运人、箱号与分件归还号，保管链全程可追溯。
- 收件响应超时（`simulate_timeout`）时数据先落库再返回 504，前端持原参数自动重试，由幂等规则兜底。

接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/loading_handover` | 清单列表与签收/缺件统计 |
| GET | `/api/loading_handover/{id}` | 清单详情：箱件、齐套、缺件登记、日志 |
| POST | `/api/loading_handover/{id}/sign` | 分箱签收（含缺件标记、504 超时模拟） |
| POST | `/api/loading_handover/{id}/transfer` | 调换运输车次（重签交接） |
| GET | `/api/loading_handover/{id}/trace/{box_code}` | 箱件追溯：原车承运人、分件归还号、保管链、后续操作 |

场景测试（临时库 + 独立端口自启服务，跑完即销毁）：

```bash
cd backend
./.venv/bin/python -I tests/test_loading_handover_scenario.py
```
