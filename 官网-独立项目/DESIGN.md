---
name: DT 官网
description: 深色产品展映与可交互的工作台章节
colors:
  paper: "#f8faf6"
  ink: "#17271f"
  muted: "#4a5e53"
  line: "#ccd8ce"
  mint: "#e2f1e5"
  stage: "#101b17"
  lime: "#dbfa8b"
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

真实工作台是视觉主角。首页首屏与工作台章节使用深色展映底、荧光绿操作和明确的浅色产品画面。其余产品介绍与实用页面回到纸白底，形成阅读节奏。

## Colors

纸白是内容基底，墨绿用于正文。深绿黑建立展映空间，荧光绿用于主操作、当前章节和进度，浅薄荷用于联系与内页介绍。深色区的辅助文字保持可读对比度。

## Layout

公开页面内容最大宽度为 1280px。桌面用固定展台串联经营、网盘和项目场景；窗口较窄、较矮或访客开启减少动态效果时，改为文字与截图顺序阅读。后台样式独立。

## Elevation & Depth

首屏用透视展开的真实截图与响应鼠标的轮廓线建立空间关系；不接管鼠标滚轮。工作台章节提供锚点导航、随滚动推进的进度线和截图遮罩切换。键盘可直接进入章节，移动端、较矮窗口和减少动态模式保留章节导航并按顺序展示截图。其他内容默认使用色块和细线分隔。

## Components

主操作用高对比实底，次要操作用细边框，焦点保持可见。更新中心始终可从页头打开，空状态不显示占位版本或失效下载按钮。
