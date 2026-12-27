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

// 动画节奏：性格预设优先（活泼/话多/软萌动得多，安静/沉稳动得少），
// 没设预设/自定义回种类本性（茸茸团团小卷活泼，青青阿玄耀安静）。
const LIVELY_SPECIES = ['cartoon_moss', 'pixel_cat', 'book_page']
export function petTempo(species, preset) {
  if (['lively', 'chatty', 'soft'].includes(preset)) return 'lively'
  if (['quiet', 'calm'].includes(preset)) return 'calm'
  if (preset === 'tsundere') return 'normal'
  return LIVELY_SPECIES.includes(species) ? 'lively' : 'calm'
}

// 双击摸它的台词：多条轮换不重复，连摸升级式制止（与 App 口径一致）。
const PAT_LINES = ['嘿嘿，摸到了', '嗯哼，再摸一下也行', '被你摸得眯起眼睛啦', '好啦好啦，我在呢', '摸够啦，去看书吧', '再摸我要躲起来啦']
export function patLine(count) {
  const n = Math.max(1, Number(count) || 1)
  return PAT_LINES[Math.min(n - 1, PAT_LINES.length - 1)]
}
