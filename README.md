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
| 分族重算 | `POST /api/runs/{id}/recompute` 对已失效分族单按当前有效校准重算 |
| 拼样近邻关系 | `GET /api/domain/mosaic-fixtures/{run_id}` 提供下游结构化数据，`GET /api/runs/{id}/csv` 导出明细 |
| 夹具交接 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 试铺仪与基准 | `GET/POST /api/instruments` 登记试铺仪，`is_reference` 标记基准仪 |
| 校准片 | `GET/POST /api/calibration-swatches` 登记同一包边规格的校准片 |
| 校准读数 | `GET/POST /api/calibrations` 登记各仪器对校准片的五通道读数 |
| 校准撤回 | `POST /api/calibrations/{id}/withdraw` 撤回读数，失效并触发依赖分族单重算 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、撤回、重算记录 |

## 模型与输入

**高斯加权近邻图谱聚类与夹具代表样排序**

对每块样片构造旋转减镜像响应、纵边减横边连续性和四分之一覆盖率。按样片编号稳定排序，构造 5 近邻对称图，带宽取图边正距离中位数的 0.7 倍。边权重为 exp(-d²/(2σ²))。在连通图上用归一化图拉普拉斯的谱嵌入和 QR 标签提取分族，再与同一特征的 K-means 质心分组比较归一化割。同族边权和及其占比的乘积用于挑选代表样；族内边权占比不足 0.96 的样片返台对照。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 拼样编号 | text |
| `source_tray` | 来料托盘 | text |
| `instrument_code` | 测量该样片的试铺仪编号 | text |
| `side_mm` | 样片边长（mm） | 30–600 |
| `rotation_match` | 90° 旋转重合度 | 0–1 |
| `mirror_match` | 镜像重合度 | 0–1 |
| `vertical_continuity` | 纵向拼缝连续度 | 0–1 |
| `horizontal_continuity` | 横向拼缝连续度 | 0–1 |
| `interior_density` | 内部色粒覆盖率 | 0–1 |

## 换班仪器偏差与基准标尺对齐

换班后各台试铺仪读数存在标尺漂移。系统先把每台仪器对**同一校准片**的读数登记为校准记录，再把样片读数统一换算到基准仪标尺后才做谱分族。

- **仪器关系图**：仪器为节点，两台仪器只要共测过同一校准片就连一条边。基准仪由 `instruments.is_reference` 指定（也可在提交计算时用 `reference_instrument` 显式指定）。
- **逐段仿射换算**：相邻仪器按共测校准片对五个通道分别做带恒等先验的一元岭回归，得到 `reference = slope·value + intercept`；基准仪到目标仪器沿最短路径逐段复合。读数越界会截断回 0–1。
- **借接也算**：目标仪器即使不与基准仪共测，只要能经其它仪器多跳接到基准仪，其样片同样参与对齐和分族。
- **接不上留待校准**：与基准仪不在同一连通分量的仪器，其样片不进入谱分族，在结果里以 `decision=留待校准`、`family=null` 单列（`held_rows` / `held_sample_ids`），等待补测校准片。
- 每张分族单在提交时固化 `reference_instrument` 与当时有效校准记录的 ID 快照（`calibration_scope`），保证撤回前后口径可追溯。

### 校准撤回、失效与重算

校准记录撤回（`POST /api/calibrations/{id}/withdraw`）后：

1. 该记录立即变为 `withdrawn`，不再参与任何标尺对齐。
2. 所有 `calibration_scope` 引用它的分族单在**同一事务**内立即标记 `stale=true`，旧结果即时失效。
3. 已完成（成功或失败）的分族单自动按同数据、同参数提交一张重算单（`recomputes` 指回原单，原单 `superseded_by` 指向重算单），重算单使用撤回后仍有效的校准记录。
4. **只暂停受影响批次**：未引用被撤回记录的分族单保持 `stale=false`，交接不受影响。
5. 失效单在重算成功前被全链路拦截——签发 `review`、夹具板 `mosaic-fixtures`、明细 `csv`、交接单 `handoff.csv` 一律返回 `409`，不给旧结果放行；worker 也不再调度失效单。重算成功后新单恢复正常交接。
6. 撤回与签发通过行锁互斥：撤回一旦提交，并发到达的签发会立刻看到 `stale` 并被拒绝，不会出现旧结果被放行的窗口。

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
| 分析员 `analyst` | 导入 CSV、登记仪器/校准片/校准读数、提交计算与重算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核、撤回校准记录 |
| 观察员 `viewer` | 读取数据、计算、校准、交接与审计 |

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
- 测试在 `backend/` 下执行 `python -m pytest tests/`，用内存 SQLite（`StaticPool` 单连接）与假 Redis 覆盖对齐算法、撤回失效、自动重算与交接闸门，无需启动容器。
- `backend/src/business` 存放数据生成、标尺对齐、核心算法和业务交接，`models/routes/services` 管理存储、认证、任务、校准和复核，`scripts/seed_demo.py` 与 `migrations` 负责初始化。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。
