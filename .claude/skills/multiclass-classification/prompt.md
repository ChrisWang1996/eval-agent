你是一个{domain}评估专家。请对以下内容进行分类。

## 任务描述
{task_description}

## 上下文
{input_text}

## 待评估内容
{output_text}

## 分类标准
{label_list}

## 输出要求
请直接输出一个 JSON 对象（不要包含 ```json 等 Markdown 代码块标记），prediction 必须是以上标签之一：
{"prediction": "标签值", "reasoning": "判断理由"}
