# 通廁图 · 城市公共卫生间无障碍设施召回值班交接

上游提供公共卫生间开放通告、门宽坡度与设备实测，下游采用带开放及设施复验版号的可用位置导航结果。

未经核验设备、不具通行条件或被突发暂停的地点立即退出召回。在线计算依据为网格近场、别名查询倒数排名融合与多项无障碍设施硬门禁。

## 模块和业务规则

- 街区步行接入点。以局部网格坐标与可通行路径数维护公共地理接入点；封路作为在线硬约束。
- 公共卫生间名录。设施固定所属街区、登记门宽、坡度和空间类别。旧址注销后不能经别名召回。
- 设施可用性实测。检验单记录门净宽、拉杆与呼铃的存在情况，最新可信且未过期的验收才进入硬约束。
- 实际开放与突发暂停。开放窗须为登记设施，关闭通知对重叠窗具有优先效力，不允许迟到发布重新打开。
- 多路召回与设施导航凭证。近场与別名路并召回候选，用街区、开放和实测设施硬约束，再按倒数排名融合；版本改变在线不给出旧路线。
- 出游名单与固定场次。名单按半小时整段开放筛选，每处只列一次，停开一分钟即退出；名单存下后集合时间不再改动，只按停开记录收窄名单。

## 使用演示记录走完整班次

1. `search-access`（viewer）提交 `{"request": "req9", "x": 12, "y": 4, "minute": 22, "radius": 10, "min_door": 90, "max_slope": 0.08, "need": "rails", "query": "oak"}`。响应状态 200，核对 `{"reason": "matched"}`。
2. `save-navigation`（operator）提交 `{"request": "req9", "x": 12, "y": 4, "minute": 22, "radius": 10, "min_door": 90, "max_slope": 0.08, "need": "rails", "query": "oak"}`。响应状态 200，核对 `{"request": "req9"}`。
3. `request-record`（viewer）提交 `{"request": "req9"}`。响应状态 200，核对 `{"selected": "WC-3"}`。
4. `close-interval`（operator）提交 `{"closure": "leak", "facility": "WC-3", "begin": 20, "end": 40, "reason": "pipe repair"}`。响应状态 200，核对 `{"closure": "leak"}`。
5. `search-access`（viewer）提交 `{"request": "req9", "x": 12, "y": 4, "minute": 22, "radius": 10, "min_door": 90, "max_slope": 0.08, "need": "rails", "query": "oak"}`。响应状态 200，核对 `{"reason": "no_verified_access"}`。
6. `save-navigation`（operator）提交 `{"request": "repeat", "x": 12, "y": 4, "minute": 22, "radius": 10, "min_door": 90, "max_slope": 0.08, "need": "rails", "query": "oak"}`。响应状态 409，核对 `{"error": "no_verified_access"}`。

## 出游名单与场次

1. `nearby-hours`（viewer）提交 `{"begin": 22, "end": 52}`，核对 `{"count": 1}`：只列在 [22, 52) 内每一分钟都开放的登记公厕。
2. `facility-rosters`（viewer）提交 `{"sessions": [{"begin": 22, "end": 52}, {"begin": 90, "end": 120}]}`，响应给出各时段名单、`labels` 与通廁图选定的 `selected`（可供处所最多者优先，其次覆盖街区最多者）。
3. `issue-activity-roster`（operator）提交 `{"activity": "trip", "sessions": [{"begin": 22, "end": 52}], "selection": "session-1"}`，核对 `{"selected": "session-1"}`；集合时间由此固定。
4. 迟到的停开记录落在集合时段内时，`activity-rosters`（viewer）提交 `{"activity": "trip"}` 仍返回原 `begin`/`end`，名单只保留全程开放的处所；全部停开时 `reason` 为 `no_facility`。
5. 重试 `issue-activity-roster` 沿用原活动号：同一时段返回原名单，改选另一时段返回 409 `activity_locked`，集合时间不改。
