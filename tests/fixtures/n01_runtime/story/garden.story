场景 SYSTEM_TITLE
赋值 FLAG:7 = 0
说 GARDEN_TITLE
输入整数
若式 RESULT:0 == 1
调用 PLANT
插值说 RETURNED:{RESULT:0}:{FLAG:7}
存档 0, "garden"
调用 MORNING
否则
读档 0
结束
返回 0

场景 PLANT
赋值 FLAG:7 += 1
插值说 PLANTED:{FLAG:7}
等候
返回 7

场景 SYSTEM_LOADEND
插值说 RESTORED:{FLAG:7}
调用 MORNING
返回 0

场景 MORNING
插值说 MORNING:{FLAG:7}
输入整数
赋值 FLAG:7 += 1
插值说 SPROUT:{FLAG:7}
等候
返回 0
