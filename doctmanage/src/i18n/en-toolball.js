// 全局浮层 ToolBall（宠物/AI 入口）文案：菜单、气泡、今日提醒、失败明说。
// 宠物名是用户内容、经 {name} 参数插入不译；菜单五项/关闭等已有词条在旧分片。
export default {
  '打开 AI 助手': 'Open AI assistant',
  '{name}，长按打开菜单，双击摸它，拖动换位置': '{name}. Long-press for the menu, double-tap to pat, drag to move',
  '{name}菜单': '{name} menu',
  // '今天还有 {n} 篇待复习' 已有词条（en-home），复用不重复定义
  '今天还有 {n} 篇待复习，已经连续学了 {d} 天': '{n} notes still to review today — {d}-day streak going',
  '今天已读 {n} 篇，复习都完成啦': 'Read {n} today — reviews all done',
  '今天的复习都完成啦，逛逛广场吧': "Today's reviews are done. Take a stroll around the Square",
  '你好呀，今天也要加油哦': "Hi there — you've got this today",
  '摸摸头，今天过得怎么样？': "A pat for you. How's your day going?",
  '小屿在呢，有什么想聊的吗？': "Here I am. Anything you'd like to chat about?",
  '累了就歇一会儿，喝口水吧': 'Tired? Take a break and have some water',
  '{line}（这一小时亲密度涨过啦）': '{line} (affinity already went up this hour)',
  '刚才那下没确认成，可能已经摸到了': "That pat didn't confirm — it may have landed",
  '刚才没摸成，{err}': "That pat didn't go through: {err}",
  '网络好像断了': 'the network seems down',
  '结果没确认成，可能已经生效了，关掉菜单再长按看看': "Couldn't confirm the result — it may have taken effect. Close the menu and long-press again to check",
  '操作失败，再试一次': 'That failed. Try again',
}
