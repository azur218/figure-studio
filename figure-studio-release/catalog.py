"""图形的字段约定：x/y/z 为数值，g/h 为类别，t 为日期，m 为多列数值。"""
GROUPS = ["关联", "偏差", "排序", "分布", "组成", "变化（时序）", "分组"]
ROLES = {"x":"数值 X", "y":"数值 Y", "z":"大小", "g":"类别", "h":"系列", "t":"日期", "m":"数值列（多选）"}
TYPES = {"x":"数值","y":"数值","z":"数值","g":"类别","h":"类别","t":"日期","m":"数值"}

ROWS = """
scatter|散点图|xy|两个连续变量是否同步变化？
bubble|带边界气泡图|xyzg|不同组的点云范围和第三个变量大小有何不同？
reg|带线性回归拟合散点图|xy|两个变量的线性趋势有多强？
jitter|抖动图|gy|各组观测值在哪里重叠？
count|计数图|xy|哪些坐标重复出现最多？
marg_hist|边缘直方图|xy|联合分布与两个变量各自的频数如何？
marg_box|边缘箱形图|xy|相关点云两侧的中位数和离群值在哪里？
corr|相关图|m|各数值变量的相关系数是多少？
pairs|矩阵图|m|各变量两两组合呈现什么形态？

div_bar|发散型条形图|gy|各类别的均值向零线哪一侧偏离？
div_text|发散型文本图|gy|哪些类别具有最大的正向或负向均值？
div_dot|发散型包点图|gy|不同类别的数值距零线多远？
div_lolli|带标记棒棒糖图|gy|各类均值的偏差方向及幅度如何？
div_area|面积图|xy|沿连续横轴的正负偏离如何变化？

rank_bar|有序条形图|gy|类别均值按大小如何排列？
lollipop|棒棒糖图|gy|各类别的排序和量级如何？
dot|包点图|gy|用共同刻度比较，各类均值相差多少？
slope|坡度图|gxy|各对象在两个条件之间如何升降？
dumbbell|哑铃图|gxy|两个配对指标的差距有多大？

hist|连续变量直方图|y|观测值集中在哪些区间？
cat_hist|分类变量直方图|g|每个类别有多少条记录？
density|密度图|y|连续分布有几个峰？
hist_kde|直方密度组合图|y|经验分布与平滑密度是否一致？
joy|Joy图|gy|多个组的分布形状怎样变化？
strip|分布式包点图|gy|逐个展示观测时，各组分布差异如何？
box|箱形图|gy|各组中位数和四分位距如何比较？
box_pts|点+箱组合图|gy|组内原始观测与箱线摘要是否一致？
violin|小提琴图|gy|组内分布的宽窄和多峰形态怎样？
pyramid|人口金字塔图|ghy|两个群体在各分层中的数量怎样比较？
categorical|分类图|gy|各类别的均值与组内变异怎样比较？

waffle|华夫饼图|gy|各成分约占多少个百分格？
pie|饼图|gy|每个成分占总体的几分之几？
treemap|树形图|gy|各组成部分的面积比例如何？
bar|基础条形图|gy|各组成类别的总量分别是多少？

time|基础时序图|ty|指标随时间如何变化？
peaks|峰谷标注时序图|ty|时序中的局部峰值和低谷在哪里？
acf|ACF/PACF自相关图|ty|当前值与哪些滞后期相关？
ccf|交叉相关图|txy|两个序列在哪些滞后下相关？
decompose|时序分解图|ty|趋势、季节性和残差各是什么样？
multi_time|多序列时序图|thy|各组时间轨迹如何比较？
dual|双Y轴时序图|txy|不同量纲的两个指标怎样共同变化？
band|误差带时序图|ty|各时点的均值和不确定程度如何变化？
stack|堆积面积图|thy|各序列对总量的贡献怎样变化？
areas|非堆积面积图|thy|各组独立的波动幅度如何比较？
calendar|日历热力图|ty|一年中哪些日期数值突出？
season|季节图|ty|不同年份的月度模式是否一致？

dendro|树状图（聚类谱系图）|m|哪些样本最先聚合？
cluster|簇状聚类图|m|聚类后的样本和变量有哪些模式？
andrews|安德鲁斯曲线|gm|不同组的多变量轮廓是否相似？
parallel|平行坐标图|gm|各组跨多个指标的轮廓如何比较？
"""
CAT = {}
for family, section in zip(GROUPS, ROWS.strip().split("\n\n"), strict=True):
    for row in section.splitlines():
        key, name, roles, question = row.split("|")
        CAT[key] = dict(id=key, name=name, roles=roles, question=question, family=family)
assert len(CAT) == 50
