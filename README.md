# BiliLive

每个直播间对应一个 Home Assistant 设备，包含一个“弹幕”Event 实体，事件类型为 `danmaku`。

在 HACS / Marketplace 添加自定义仓库 `https://github.com/bsdayo/ha-bililive`，类型选 **Integration**，安装后重启 Home Assistant（需 2026.12+）。在“设置 → 设备与服务”添加 **BiliLive**，填写直播间号。

可选填写浏览器 Cookie 中原始、未 URL 解码的 `SESSDATA`，以获取完整昵称和 UID；留空时用户信息可能打码。凭据失效会暂停接收并提示重新认证，可通过“重新配置”更新或清空凭据。

实体状态为最近收到弹幕的时间；属性包含真实 `room_id`、`text`、`uid`、`username`、`timestamp_ms`，以及消息中已有的头像、房管、舰长和粉丝牌信息。自动化示例（替换为实际实体 ID）：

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
