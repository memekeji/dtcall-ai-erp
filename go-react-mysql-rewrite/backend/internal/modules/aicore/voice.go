package aicore

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"
)

func runLocalSTT(ctx context.Context, audio io.Reader, suffix string) (string, error) {
	command := strings.TrimSpace(os.Getenv("DTCALL_STT_COMMAND"))
	if command == "" {
		return "", fmt.Errorf("本地STT未配置，请设置DTCALL_STT_COMMAND")
	}
	f, e := os.CreateTemp("", "dtcall-stt-*"+suffix)
	if e != nil {
		return "", e
	}
	path := f.Name()
	defer os.Remove(path)
	defer f.Close()
	if _, e = io.Copy(f, audio); e != nil {
		return "", e
	}
	if e = f.Close(); e != nil {
		return "", e
	}
	out, e := exec.CommandContext(ctx, command, path).Output()
	if e != nil {
		return "", fmt.Errorf("本地STT执行失败: %w", e)
	}
	text := strings.TrimSpace(string(out))
	if text == "" {
		return "", fmt.Errorf("未识别到语音内容")
	}
	return text, nil
}
func runLocalTTS(ctx context.Context, text string) ([]byte, error) {
	command := strings.TrimSpace(os.Getenv("DTCALL_TTS_COMMAND"))
	if command == "" {
		return nil, fmt.Errorf("本地TTS未配置，请设置DTCALL_TTS_COMMAND")
	}
	process := exec.CommandContext(ctx, command)
	process.Stdin = strings.NewReader(text)
	out, e := process.Output()
	if e != nil {
		return nil, fmt.Errorf("本地TTS执行失败: %w", e)
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("本地TTS未返回音频")
	}
	return out, nil
}
