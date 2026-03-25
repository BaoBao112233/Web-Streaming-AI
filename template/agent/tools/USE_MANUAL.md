You can add any tools you need into this folder like a example.

Example tools:

- `search.py`: nhóm các tiện ích tìm kiếm (ví dụ Google Search)
- `todo_status.py` (nằm trong agent): dùng StructuredTool để báo cáo tiến độ kế hoạch

Gợi ý:

- Mỗi tool nên có mô tả ngắn gọn, đầu vào/đầu ra rõ ràng.
- Ưu tiên dùng `StructuredTool.from_function` hoặc kế thừa `BaseTool` để dễ tích hợp với LangChain.
- Nếu tool cần truy cập mạng hoặc API, hãy cấu hình khóa trong `.env` và đọc thông qua `template.configs.environments`.

