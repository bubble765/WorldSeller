"use client";

import "./globals.css";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const NAV_ITEMS = [
  { href: "/", label: "首页" },
  { href: "/#works", label: "作品" },
  { href: "/#analysis", label: "分析" },
  { href: "/upload", label: "分析页" }
];

export default function RootLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const activeSection =
    pathname === "/" ? "/" :
    pathname.startsWith("/upload") || pathname.startsWith("/workflow") || pathname.startsWith("/result") ? "/upload" :
    pathname;

  return (
    <html lang="zh-CN">
      <body>
        <div className="app-shell">
          <header className="site-header">
            <div className="site-bar">
              <Link className="brand-link" href="/">
                <span className="brand-mark" aria-hidden="true" />
                <span className="brand-name">WorldSeller</span>
              </Link>
              <nav className="site-nav" aria-label="Primary">
                {NAV_ITEMS.map((item) => (
                  <Link key={item.href} href={item.href} className={activeSection === item.href ? "active" : ""}>
                    {item.label}
                  </Link>
                ))}
              </nav>
            </div>
          </header>
          <div className="shell">{children}</div>
          <footer className="site-footer">
            <div className="site-footer-bar">
              <div className="site-footer-brand">
                <span className="brand-mark" aria-hidden="true" />
                <span>WorldSeller</span>
              </div>
              <nav className="site-footer-links" aria-label="Footer">
                <Link href="#">隐私政策</Link>
                <Link href="#">服务条款</Link>
                <Link href="#">Global Compliance</Link>
                <Link href="#">Methodology</Link>
              </nav>
              <div className="site-footer-copy">© 2024 WorldSeller Global Intelligence. 保留所有权利。</div>
            </div>
          </footer>
        </div>
      </body>
    </html>
  );
}
