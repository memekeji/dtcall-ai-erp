package serviceconfig

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var errNotFound = errors.New("service configuration not found")

type ServiceConfig struct {
	ID               int64      `json:"id"`
	Name             string     `json:"name"`
	Category         string     `json:"category"`
	Provider         string     `json:"provider"`
	APIKey           string     `json:"api_key"`
	APISecret        string     `json:"api_secret"`
	BaseURL          string     `json:"base_url"`
	TemplateID       string     `json:"template_id"`
	SignName         string     `json:"sign_name"`
	RequestRateLimit int        `json:"request_rate_limit"`
	MaxAudioSize     int64      `json:"max_audio_size"`
	SupportedFormats string     `json:"supported_formats"`
	ExtraConfig      string     `json:"extra_config"`
	Enabled          bool       `json:"is_enabled"`
	Status           string     `json:"status"`
	LastTestTime     *time.Time `json:"last_test_time,omitempty"`
	LastError        string     `json:"last_error"`
	Description      string     `json:"description"`
}

type Store interface {
	List(context.Context) ([]ServiceConfig, error)
	Get(context.Context, int64) (ServiceConfig, error)
	Save(context.Context, ServiceConfig) (ServiceConfig, error)
	Delete(context.Context, int64) error
	SetEnabled(context.Context, int64, bool) (ServiceConfig, error)
	RecordTest(context.Context, int64, string, string) (ServiceConfig, error)
}

type Authorizer interface {
	Require(string, http.Handler) http.Handler
}

type ProviderOption struct {
	Value string `json:"value"`
	Text  string `json:"text"`
}

var providerOptions = map[string][]ProviderOption{
	"sms":      {{"aliyun", "阿里云"}, {"tencent", "腾讯云"}, {"huawei", "华为云"}, {"baidu", "百度云"}},
	"stt":      {{"aliyun", "阿里云"}, {"tencent", "腾讯云"}, {"baidu", "百度云"}, {"azure", "Azure"}},
	"tts":      {{"aliyun", "阿里云"}, {"tencent", "腾讯云"}, {"baidu", "百度云"}, {"azure", "Azure"}, {"custom", "自定义/内网网关"}},
	"ocr":      {{"aliyun", "阿里云"}, {"tencent", "腾讯云"}, {"baidu", "百度云"}},
	"ai":       {{"openai", "OpenAI"}, {"azure", "Azure OpenAI"}, {"anthropic", "Anthropic"}, {"baidu", "百度文心"}, {"aliyun", "阿里通义千问"}, {"tencent", "腾讯混元"}, {"zhipu", "智谱AI"}},
	"document": {{"onlyoffice", "ONLYOFFICE"}},
}

func Providers(category string) []ProviderOption { return providerOptions[category] }
func statusFor(enabled bool) string {
	if enabled {
		return "active"
	}
	return "inactive"
}
