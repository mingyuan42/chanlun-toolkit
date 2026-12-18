//! chanlun CLI：读取 CSV，输出结构摘要与结构化 JSON
//!
//! 用法：chanlun <csv> [--label 名称] [--json out.json]

use chanlun_core::{analyze_csv, summary_text};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args[0] == "-h" || args[0] == "--help" {
        eprintln!("用法: chanlun <csv> [--label 名称] [--json out.json]");
        std::process::exit(if args.is_empty() { 1 } else { 0 });
    }
    let csv = &args[0];
    let mut label = "标的".to_string();
    let mut json_out: Option<String> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--label" => {
                i += 1;
                if i < args.len() {
                    label = args[i].clone();
                }
            }
            "--json" => {
                i += 1;
                if i < args.len() {
                    json_out = Some(args[i].clone());
                }
            }
            other => {
                eprintln!("未知参数: {}", other);
                std::process::exit(2);
            }
        }
        i += 1;
    }
    match analyze_csv(csv, &label) {
        Ok(r) => {
            print!("{}", summary_text(&r));
            if let Some(p) = json_out {
                match serde_json::to_string_pretty(&r) {
                    Ok(s) => {
                        if let Err(e) = std::fs::write(&p, s) {
                            eprintln!("写入 JSON 失败 {}: {}", p, e);
                            std::process::exit(1);
                        }
                        println!("\n结构化结果已保存: {}", p);
                    }
                    Err(e) => {
                        eprintln!("序列化失败: {}", e);
                        std::process::exit(1);
                    }
                }
            }
        }
        Err(e) => {
            eprintln!("错误: {}", e);
            std::process::exit(1);
        }
    }
}
