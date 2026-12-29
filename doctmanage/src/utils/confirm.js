// 全局小确认框统一出口：居中、小、只问一句话（删除/撤销这类不可逆动作才用）。
// 提示类消息走 utils/toast.js；这里是 ElMessageBox 的唯一出口，
// 不要在别处直接调 ElMessageBox（守卫测试 webToastConfirmGuard1229 防回潮）。
// 用法与原来一致：await confirmDialog(文案, 标题, { confirmButtonText, cancelButtonText, type })
// 点确定 resolve、点取消/关闭 reject，调用方 try/catch 即可，文案与语义不变。
import { ElMessageBox } from 'element-plus'

export function confirmDialog(message, title, options = {}) {
  const defaults = { customClass: 'zhiyu-confirm', confirmButtonText: '确定', cancelButtonText: '取消' }
  const merged = { ...defaults, ...options }
  // 调用方自带样式类（如手绘删除的 zhy-doodle-confirm）时与小框样式叠加，不互相顶掉
  if (options.customClass) merged.customClass = 'zhiyu-confirm ' + options.customClass
  return ElMessageBox.confirm(message, title, merged)
}
export default confirmDialog
