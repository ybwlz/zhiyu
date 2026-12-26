// 网页宠物纯逻辑（可单测）：解锁差额、喂食/互动结果话术、
// 性格校验、亲密度/成长进度话术。数据都来自 /api/pet 真实字段。
export function unlockShortfall(card, coins) {
  const price = Number(card?.unlock_coins) || 0
  const have = Number(coins) || 0
  return Math.max(0, price - have)
}

// fed 是后端实际喂到的成长值：0 = 今天已喂过，不假装喂成功。
export function checkinMsg(fed) {
  return fed > 0 ? '喂好了，它很开心' : '今天已经喂过啦，明天再来'
}

// 互动亲密度一小时同类只涨一次（fed=0），心情仍会涨——明说哪样没涨。
export function interactMsg(kind, fed) {
  const name = { tap: '摸摸', focus: '专注陪伴', sleep: '哄睡', chat: '聊天' }[kind] || '互动'
  if (fed > 0) return kind === 'sleep' ? '哄它睡下了，亲密度涨了' : `${name}成功，亲密度涨了`
  return `这一小时已经${name}过啦，亲密度没再涨，心情还是变好了`
}

export function personalityError(text) {
  const t = String(text || '').trim()
  if (!t) return '先写一句性格描述'
  if (t.length > 500) return '性格描述太长了，500 字以内'
  return ''
}

export function intimacyLine(pet) {
  if (!pet) return ''
  if (!pet.next_intimacy_at) return '已经最亲啦'
  return `再攒 ${pet.next_intimacy_at - (pet.intimacy || 0)} 点升级解锁新台词`
}

export function growthLine(pet) {
  if (!pet) return ''
  if (!pet.next_stage_at) return '已经成熟了，它会一直陪着你'
  return `再攒 ${pet.next_stage_at - (pet.growth || 0)} 点成长值，它会长大一层`
}
