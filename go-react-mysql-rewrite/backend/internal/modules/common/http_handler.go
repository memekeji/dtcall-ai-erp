package common

import (
	"encoding/json"
	"net/http"
	"time"
)

type quote struct {
	Text   string
	Author string
}

var dailyQuotes = []quote{
	{"每一发奋努力的背后，必有加倍的赏赐。", "拿破仑·希尔"},
	{"成功不是将来才有的，而是从决定去做的那一刻起，持续累积而成。", "佚名"},
	{"人生没有彩排，每一天都是现场直播。", "佚名"},
	{"与其临渊羡鱼，不如退而结网。", "佚名"},
	{"昨天的辉煌已过去，今天的奋斗更重要。", "佚名"},
	{"态度决定高度，细节决定成败。", "佚名"},
	{"不为失败找借口，只为成功找方法。", "佚名"},
	{"世界上只有一种英雄主义，就是在认清生活真相之后依然热爱生活。", "罗曼·罗兰"},
	{"人生的价值，并不是用时间，而是用深度去衡量的。", "列夫·托尔斯泰"},
	{"我唯一知道的就是我一无所知。", "苏格拉底"},
	{"成功的关键在于相信自己有成功的能力。", "拿破仑·希尔"},
	{"不要等待机会，而要创造机会。", "佚名"},
	{"你的时间有限，不要浪费于重复别人的生活。", "乔布斯"},
	{"即使是不成熟的尝试，也胜于胎死腹中的策略。", "佚名"},
	{"生活不是等待暴风雨过去，而是学会在雨中跳舞。", "佚名"},
	{"失败只有一种，那就是放弃。", "佚名"},
	{"当你停止尝试的时候，就是你失败的时候。", "佚名"},
	{"没有口水与汗水，就没有成功的泪水。", "佚名"},
	{"目标的坚定是性格中最必要的力量源泉之一。", "佚名"},
	{"人之所以能，是相信能。", "佚名"},
}

type Handler struct{ now func() time.Time }

func NewHandler() Handler { return Handler{now: time.Now} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /common/daily-quote/", h.dailyQuote)
	mux.HandleFunc("GET /api/common/daily-quote/", h.dailyQuote)
}

func (h Handler) dailyQuote(w http.ResponseWriter, _ *http.Request) {
	today := h.now().Local()
	quote := dailyQuotes[(today.YearDay()-1)%len(dailyQuotes)]
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"code": 0,
		"data": map[string]string{"text": quote.Text, "author": quote.Author},
	})
}
