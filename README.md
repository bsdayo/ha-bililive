# BiliLive

每个直播间对应一个 Home Assistant 设备，包含一个“弹幕”Event 实体，事件类型为 `danmaku`。

在 HACS / Marketplace 添加自定义仓库 `https://github.com/bsdayo/ha-bililive`，类型选 **Integration**，安装后重启 Home Assistant（需 2026.12+）。在“设置 → 设备与服务”添加 **BiliLive**，填写直播间号。

可选填写浏览器 Cookie 中原始、未 URL 解码的 `SESSDATA`，以获取完整昵称和 UID；留空时用户信息可能打码。凭据失效会暂停接收并提示重新认证，可通过“重新配置”更新或清空凭据。

实体状态 `trigger.to_state.state` 为最近接收弹幕的时间（ISO 8601）；尚无记录时为 `unknown`，凭据失效时为 `unavailable`。收到弹幕后，可通过 `trigger.to_state.attributes` 读取以下字段；可选字段仅在上游提供时出现。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `event_type` | 字符串 | 本次事件类型，固定为 `danmaku` |
| `event_types` | 字符串列表 | 支持的事件类型，固定为 `["danmaku"]` |
| `room_id` | 整数 | 当前直播间的真实房间 ID |
| `text` | 字符串 | 弹幕文本 |
| `uid` | 整数 | 发送者 UID，匿名接收时可能为 `0` |
| `username` | 字符串 | 发送者昵称，匿名接收时可能打码 |
| `timestamp_ms` | 整数或 `null` | 弹幕来源时间，Unix 毫秒时间戳；缺失时为 `null` |
| `is_admin` | 布尔值，可选 | 发送者是否为房管 |
| `guard_level` | 整数，可选 | 大航海等级：`0` 无、`1` 总督、`2` 提督、`3` 舰长 |
| `avatar_url` | 字符串，可选 | 发送者头像 URL |
| `medal` | 对象，可选 | 发送者佩戴的粉丝牌，包含以下三个字段 |
| `medal.level` | 整数 | 粉丝牌等级 |
| `medal.name` | 字符串 | 粉丝牌名称 |
| `medal.room_id` | 整数 | 粉丝牌所属直播间 ID，可能与当前直播间不同 |
| `friendly_name` | 字符串 | Home Assistant 生成的实体显示名称 |

自动化示例（替换为实际实体 ID）：

```yaml
alias: 弹幕开灯
triggers:
  - trigger: event.received
    target:
      entity_id: event.bilibili_123456_danmaku
    options:
      event_type: danmaku
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.text == '开灯' }}"
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room
```

协议实现参考 [blivedm](https://github.com/xfgryujk/blivedm)（MIT）。
