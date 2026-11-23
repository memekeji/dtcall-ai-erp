---
name: DT 官网
description: 以真实工作台为中心的产品展览
colors:
  paper: "#f8faf6"
  ink: "#17271f"
  muted: "#4a5e53"
  line: "#ccd8ce"
  mint: "#e2f1e5"
  stage: "#cdd0f6"
  lime: "#d9f781"
rounded:
  control: "6px"
  frame: "8px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "#ffffff"
    rounded: "{rounded.control}"
    height: "48px"
---

# DT 官网设计系统

## Overview

真实工作台是视觉主角。首页用纸白底和淡紫展台承载真实后台截图；更新与联系等实用页面沿用同一排版和控件，不延续首页的滚动叙事。

## Colors

纸白是页面基底，墨绿用于正文和主要操作，浅薄荷用于联系页与内页介绍，淡紫建立截图展台的层次。亮青绿只用于重点动作、版本标记和品牌字标。

## Layout

公开页面内容最大宽度为 1280px。桌面用固定展台串联经营、网盘和项目场景；窗口较窄、较矮或访客开启减少动态效果时，改为文字与截图顺序阅读。后台样式独立。

## Elevation & Depth

首屏截图用带偏移的软阴影表现展开。其他章节默认使用色块和细线分隔，不使用浮层堆叠。

## Components

主操作用高对比实底，次要操作用细边框，焦点保持可见。更新中心始终可从页头打开，空状态不显示占位版本或失效下载按钮。
