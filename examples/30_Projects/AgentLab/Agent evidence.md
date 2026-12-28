# From retrieval to evidence · 从检索到证据

*Teaching example · 合成数据，禁止用作实证。*

## Question · 问题

Can we count every retrieved passage as support? 检索命中能否直接作为论据？

## Method · 方法

Score each of six fictional claims for retrieval and direct support. Only count a match if the excerpt addresses the claim and units. 对六条虚构陈述核查对象和单位。

## Results · 结果

Five claims had a hit. Three had support. 检索命中五条，其中三条得到支持。

## Discussion · 讨论

Inspect B and E before generalizing. 核对原句后再写入结论。延伸阅读 [Lewis et al.](https://arxiv.org/abs/2005.11401)。

![Retrieval](../../30_Projects/AgentLab/f1.svg)

![Support](../../30_Projects/AgentLab/f2.svg)

![Among 5 hits](../../30_Projects/AgentLab/f3.svg)

![Audit](../../30_Projects/AgentLab/f4.svg)

[Six teaching cases](synthetic.csv)
