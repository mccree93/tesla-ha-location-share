# Tesla + Home Assistant 临时实时位置共享

基于 **TeslaMate、MQTT、Home Assistant、腾讯地图与企业微信** 的个人车辆实时位置共享方案。

当车机导航目的地进入预设 Zone（例如公司）时，Home Assistant 自动创建一条有有效期的临时链接，并通过企业微信发送。接收人打开链接后可查看车辆当前位置、已行驶轨迹与预计剩余到达时间；车辆到达目标 Zone、会话超时或手动结束后，链接立即失效。

> 本项目面向个人自托管场景。请只向可信联系人发送临时链接，并自行评估公网暴露与位置隐私风险。

## 功能

- 以车机导航终点的 Home Assistant Zone 作为自动触发条件
- 临时、高随机 Token 链接，默认有效 2 小时，可指定 1–120 分钟
- 企业微信推送链接，支持普通文本或图文消息
- 腾讯地图实时展示车辆位置
- WGS84 坐标在网页端转换为 GCJ-02，避免国内地图底图偏移
- 显示本次会话内的实际行驶轨迹
- 网页每 10 秒刷新位置与轨迹
- 显示 TeslaMate 导航预计剩余时间（向上取整为分钟）
- 车辆进入目标 Zone 时自动停止共享
- 本地 Python 客户端支持手动创建、查询和停止会话
- 服务不依赖数据库；会话、轨迹和链接仅保存在内存中

## 架构

```text
Tesla 车辆
  ↓
TeslaMate → MQTT Broker → Home Assistant
                            ├─ 识别导航终点 Zone
                            ├─ 写入车辆位置 / ETA
                            └─ 企业微信通知
  ↓
临时位置共享服务 → 腾讯地图网页
```

## 目录说明

```text
.
├─ server/
│  ├─ location-share-server.py           # 无数据库的位置共享服务
│  └─ docker-compose.example.yml         # 服务部署模板
├─ home-assistant/
│  └─ location-share.example.yaml        # REST Command 与自动化示例
├─ client/
│  ├─ tesla-location-share-client.py     # 手动控制客户端
│  └─ tesla-location-share.env.template  # 私密配置模板
├─ mosquitto/
│  └─ mosquitto.conf.example
├─ teslamate-docker-compose.example.yml
└─ .gitignore
```

## 前置条件

1. 已部署 TeslaMate，且可将车辆数据发布到 MQTT。
2. Home Assistant 已从 MQTT 创建至少以下实体：
   - `device_tracker.tesla_location`：车辆当前位置
   - `device_tracker.tesla_active_route_location`：车机导航终点
   - `sensor.tesla_active_route_minutes_to_arrival`：导航剩余分钟
   - `sensor.tesla_state`：车辆状态
3. 已在 Home Assistant 创建目标 Zone，例如 `zone.work`。
4. 已申请腾讯地图 JavaScript API GL Key。
5. 已有企业微信通知服务，或准备自行替换为其他通知方式。

## 1. 部署 TeslaMate 与 MQTT

将 `teslamate-docker-compose.example.yml` 复制到 NAS 的部署目录，替换下面所有占位值：

- `ENCRYPTION_KEY`
- `DATABASE_PASS`

再将 `mosquitto/mosquitto.conf.example` 保存为该部署目录的 `mosquitto/mosquitto.conf`。

启动：

```bash
docker compose up -d
```

> 示例中 MQTT 开启匿名访问，仅适用于可信内网。不要把 1883 映射到公网。

## 2. 部署位置共享服务

复制 `server/docker-compose.example.yml` 与 `server/location-share-server.py` 到同一目录，修改 Compose 中的：

| 配置 | 说明 |
| --- | --- |
| `ADMIN_KEY` | 至少 32 位随机字符串；HA 与本地客户端必须使用同一个值 |
| `TMAP_KEY` | 腾讯地图 JavaScript API GL Key |
| `PUBLIC_BASE_URL` | 接收人访问的公网基础地址，例如 `http://example-ddns.example:13579` |
| `SESSION_TTL_SECONDS` | 自动创建会话的默认有效期，单位秒 |

启动：

```bash
docker compose up -d
```

服务接口：

| 接口 | 用途 |
| --- | --- |
| `POST /api/session` | 创建会话；可传 `ttl_seconds`，范围 60–7200 |
| `POST /api/location` | 写入车辆位置、状态和 ETA |
| `POST /api/stop` | 停止当前会话 |
| `GET /api/status` | 查询当前会话 |
| `GET /p/<token>` | 临时位置网页 |
| `GET /api/public/<token>` | 网页获取公开位置数据 |

所有管理接口都需要请求头：

```text
X-Admin-Key: <ADMIN_KEY>
```

## 3. 配置 Home Assistant

将 `home-assistant/location-share.example.yaml` 中的内容合并到 HA 配置：

1. 将 `192.168.x.x` 改为 NAS 内网 IP。
2. 将 `replace-with-the-server-admin-key` 改为服务端的 `ADMIN_KEY`。
3. 将 `zone.work` 改为你的目标 Zone（例如 `zone.company`）。
4. 将 `notify.replace_with_your_wecom_notify_service` 改为你的企业微信通知服务实体。
5. 根据自己的实体 ID 调整 MQTT/TeslaMate 实体名称。

然后重载 YAML 配置或重启 Home Assistant。

### 企业微信图文消息注意事项

若通知组件支持 `news` 类型，动态 URL 模板需作为字符串写入：

```yaml
url: "{{ share.content.url | string }}"
```

不要写成未加引号的 `url: {{ share.content.url }}`，否则部分通知组件的自动化路径可能出现 Unicode 转义显示异常。

## 4. 本地手动控制

复制模板：

```bash
cp client/tesla-location-share.env.template ~/.workbuddy/tesla-location-share.env
```

编辑私密配置文件，填入实际公网地址和 `ADMIN_KEY`。该文件不要上传、发送或提交到 Git。

常用命令：

```bash
python client/tesla-location-share-client.py create --minutes 30
python client/tesla-location-share-client.py create --minutes 15
python client/tesla-location-share-client.py status
python client/tesla-location-share-client.py stop
```

## 隐私与安全

- 临时链接是访问凭据；只发给可信联系人，并使用尽可能短的有效期。
- 当前示例以 HTTP 部署，适用于个人短时使用。HTTP 会让位置与 `ADMIN_KEY` 在公网传输时缺少 TLS 加密。
- 若需要更好的安全性、微信无非标准端口提示或浏览器定位能力，请在 443 上部署 HTTPS 反向代理，然后将 `PUBLIC_BASE_URL` 改为 HTTPS 地址。
- 反向代理完成验证后，建议删除路由器上的公网 `13579` 端口映射，仅保留 HTTPS 入口。
- 不要提交实际数据库密码、Token、API Key、NAS 内网地址、DDNS 域名、证书文件、运行日志或 `.workbuddy/` 目录。

## 已知限制

- 单会话模式：创建新链接会立即替代旧链接。
- 服务重启后，内存中的临时会话和轨迹会丢失。
- 轨迹只从会话创建后开始记录，最多保留 3000 个点；到上限时自动抽稀。
- 网页 10 秒刷新一次，但车辆实际坐标刷新频率取决于 TeslaMate、Tesla API、车辆状态和网络。
- 自动化示例中的 `zone.work` 仅为模板，请替换为真实目标 Zone。

## 不包含的内容

本仓库故意不包含：

- 真实密钥、密码、Token
- 真实 NAS 地址、DDNS 域名与证书路径
- 用户位置、轨迹与会话链接
- Home Assistant 私人配置与运行日志
- WorkBuddy 项目记忆文件
