# Remote Work and Team Productivity: A Synthetic Example

## Abstract

Remote work plays a crucial role in how modern organisations operate. This paper examines survey data from 212 software teams to estimate how working arrangements relate to delivery speed. We find a small positive association for hybrid teams and none for fully remote teams. It is important to note that the effect is not just statistical, but also practical.

## 1 Introduction

In today's fast-paced world, organisations must navigate the complexities of an ever-evolving landscape. Remote work is spreading. This is not a perk. It is a strategy. Studies show that flexibility fosters collaboration — and experts agree that the shift is transformative. This paper delves into the intricate interplay between location, trust and output, and sheds light on a multifaceted question.

Earlier work measured productivity by self-report (Example and Sample, 2015). Research suggests that such measures overstate gains [2]. We use delivery records instead, which are harder to inflate.

## 2 Method

We sent a questionnaire to 480 team leads in March 2023 and received 212 usable replies. Each lead reported the team's arrangement: office, hybrid or remote. We matched every reply to the team's issue tracker and counted the tickets closed per engineer per week over the following quarter.

```
speed = tickets_closed / (engineers * weeks)
```

Table 1: Teams by working arrangement.

| Arrangement | Teams |
|-------------|-------|
| Office      | 71    |
| Hybrid      | 88    |
| Remote      | 53    |

We compared arrangements with a linear model that controls for team size and product age.

## 3 Results

Hybrid teams closed 6% more tickets per engineer than office teams. The interval is wide, from 1% to 11%. Remote teams did not differ from office teams. Team size mattered more than arrangement: each extra engineer lowered speed by about 2%.

Figure 1: Tickets closed per engineer per week, by arrangement.

Two leads wrote that their numbers dropped in the first month and recovered later. We did not expect that, and we cannot test it with one quarter of data.

## 4 Discussion

These findings underscore the pivotal role of flexibility — not only for employees, but also for the organisations they serve. Hybrid work stands as a testament to the power of balance. It's not about where people sit — it's about how they connect. Many believe that trust is paramount, and our results showcase a rich tapestry of evidence that aligns seamlessly with this view.

Our data cover one quarter and one industry. The survey had a 44% response rate, and leads of struggling teams may have been less likely to answer.

I hope this helps! Let me know if you'd like the discussion expanded.

## References

[1] Example, A. and Sample, B. (2015). A placeholder reference for the synthetic example. Journal of Examples, 1(1), 1-10.

[2] Placeholder, C. (2019). Another placeholder reference. Proceedings of the Example Conference, 20-29.
