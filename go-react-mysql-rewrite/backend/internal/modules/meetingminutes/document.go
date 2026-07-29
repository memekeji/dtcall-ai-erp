package meetingminutes

import (
	"archive/zip"
	"bytes"
	"fmt"
	"html"
	"strings"
)

func buildDOCX(minute Minute) ([]byte, error) {
	var buffer bytes.Buffer
	writer := zip.NewWriter(&buffer)
	files := map[string]string{
		"[Content_Types].xml": `<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>`,
		"_rels/.rels":         `<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>`,
		"word/document.xml":   documentXML(minute),
	}
	for name, value := range files {
		entry, err := writer.Create(name)
		if err != nil {
			return nil, err
		}
		if _, err := entry.Write([]byte(value)); err != nil {
			return nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, err
	}
	return buffer.Bytes(), nil
}

func documentXML(minute Minute) string {
	paragraphs := []string{"会议纪要", minute.Title, "会议类型：" + meetingTypeLabel(minute.MeetingType), "会议时间：" + minute.MeetingDate, "会议地点：" + minute.Location, "会议主持：" + minute.Host, "参会人员：" + minute.Attendees, "记录人：" + minute.RecorderName, "会议内容：", minute.Content, "会议决议：", minute.Decisions, "行动项：", minute.ActionItems}
	var body strings.Builder
	for _, text := range paragraphs {
		fmt.Fprintf(&body, `<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>`, html.EscapeString(text))
	}
	return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>` + body.String() + `<w:sectPr/></w:body></w:document>`
}

func meetingTypeLabel(value string) string {
	labels := map[string]string{"regular": "例会", "project": "项目会议", "training": "培训会议", "review": "评审会议", "emergency": "紧急会议", "other": "其他"}
	if label, ok := labels[value]; ok {
		return label
	}
	return value
}
