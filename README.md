# 隅拼工房·铺地马赛克拼样分族

根据旋转、镜像和拼缝连续性给同规格试铺样片分族，配齐可复用夹具和代表样。

隅拼旧砖工房试铺组 · 9 人，返制售票厅的马赛克铺地图案。托盘到货后，试铺员用 180 mm 标准框比较样片与旋转、镜像副本，再试贴上下缝和左右缝。带班员把五个响应分数登记在试铺表中，按肉眼相似程度决定哪些样片可以轮用夹具。

- 旋转和镜像响应会随花型连续变化，按单一响应硬分容易把同族两端打散。
- 来料托盘只是周转顺序，一份托盘中混合多族，跨托盘的近似样片也经常共用夹具。
- 边界样片需要重新试拼，夹具代表样未签发时也不能直接向切割台交件。

**上游** 导入同一包边规格的样片号、来料托盘、90° 旋转及镜像重合分数、纵横边缝连续分数和内部色粒覆盖率。

**下游** 给试铺组输出分族与返台对照名单，给夹具管理员输出代表样位置和已签发样片集合。

## 业务接口

| 模块 | 接口 |
|---|---|
| 试铺样片批 | `GET /api/datasets` 查询，`POST /api/datasets` 按内容哈希登记 CSV |
| 夹具分族单 | `POST /api/runs` 提交异步计算，`GET /api/runs/{id}` 读取状态、结果和指标 |
| 拼样近邻关系 | `GET /api/domain/mosaic-fixtures/{run_id}` 提供下游结构化数据，`GET /api/runs/{id}/csv` 导出明细 |
| 夹具交接 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、退回记录 |

## 模型与输入

**高斯加权近邻图谱聚类与夹具代表样排序**

对每块样片构造旋转减镜像响应、纵边减横边连续性和四分之一覆盖率。按样片编号稳定排序，构造 5 近邻对称图，带宽取图边正距离中位数的 0.7 倍。边权重为 exp(-d²/(2σ²))。在连通图上用归一化图拉普拉斯的谱嵌入和 QR 标签提取分族，再与同一特征的 K-means 质心分组比较归一化割。同族边权和及其占比的乘积用于挑选代表样；族内边权占比不足 0.96 的样片返台对照。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 拼样编号 | text |
| `source_tray` | 来料托盘 | text |
| `side_mm` | 样片边长（mm） | 30–600 |
| `rotation_match` | 90° 旋转重合度 | 0–1 |
| `mirror_match` | 镜像重合度 | 0–1 |
| `vertical_continuity` | 纵向拼缝连续度 | 0–1 |
| `horizontal_continuity` | 横向拼缝连续度 | 0–1 |
| `interior_density` | 内部色粒覆盖率 | 0–1 |

运行参数 `family_count` 默认 2，范围 2–6。以拟用的共享夹具数量作为谱聚类的目标族数，必须为整数。

数据不足或输入口径不成立时，任务返回 `failed` 及诊断信息。演示使用固定种子；可用数据版本 SHA-256、运行参数与依赖版本复现。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19507/healthz
```

API `http://127.0.0.1:19507`，OpenAPI 入口 `/docs`，数据库端口 `18007`（loopback）。
网关、FastAPI、计算 worker、MySQL 8、Redis 均由 Compose 管理。SQLAlchemy 负责持久化，scikit-learn/NumPy 与 SciPy 用于计算。

默认演示账号的邮箱为 `analyst@demo.local`、`reviewer@demo.local` 和 `viewer@demo.local`，统一密码 `Yangfan-demo-2026`。

| 角色 | 权限 |
|---|---|
| 分析员 `analyst` | 导入 CSV、提交计算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核 |
| 观察员 `viewer` | 读取数据、计算、交接与审计 |

```bash
curl -fsS http://127.0.0.1:19507/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}'
```

携带返回的 `token`，以 `Authorization: Bearer <token>` 访问业务接口。

## 演示班次

种子数据 `隅拼_售票厅180mm试铺响应_2026-11-29.csv` 的文件可从数据版本接口导出。

1. 08:40 试铺组从四个托盘登记 72 块同边长场地试铺样。
2. 08:55 分析员导入隅拼_售票厅180mm试铺响应_2026-11-29.csv，提交目标夹具族数 2。
3. 09:02 检查谱分族与质心基线的归一化割，谱分族保留了更多相似图边权。
4. 09:06 把 YP-M01 送回标准框做对照，定位各族代表样 YP-M10 和 YP-M50。
5. 09:12 复核员签发 YP-M10 和常规试拼样 YP-M12。
6. 09:16 夹具管理员在分族接口确认 JP-180-F-01 只交接签发的两块样片，第二套夹具等待签审。

## 维护

- 在容器内重播 seed，执行 `docker compose exec -T backend python -m scripts.seed_demo`。同内容只登记一次。
- 本地开发可安装 `backend/requirements.txt`，进入 `backend/` 后为 API 与 worker 设置相同的数据库和 Redis 连接，再分别运行 `uvicorn src.main:app` 和 `python -m src.worker`。
- `backend/src/business` 存放数据生成、核心算法和业务交接，`models/routes/services` 管理存储、认证、任务和复核，`scripts/seed_demo.py` 与 `migrations` 负责初始化。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。
