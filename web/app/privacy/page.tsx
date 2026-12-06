import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "개인정보 처리방침 · WHYs" };

const EFFECTIVE_DATE = "2026-12-06";

const sections: { title: string; body: React.ReactNode }[] = [
  {
    title: "1. 수집하는 정보",
    body: (
      <ul className="list-disc space-y-1 pl-5">
        <li>
          로그인 정보: Google 계정으로 로그인하면 이메일 주소와 기본 프로필이, 이메일 링크로 로그인하면
          입력한 이메일 주소가 인증 서비스(Supabase)에 저장됩니다.
        </li>
        <li>
          직접 입력한 기록: 매수·매도 내역(종목, 날짜, 가격, 수량), 산 이유(유형, 메모, 선택한 공시 제목),
          팔 조건, 매도 후 복기.
        </li>
        <li>서비스가 만든 기록: 가격·차트 조건과 중요 공시 알림, 알림을 읽은 시각.</li>
        <li>
          브라우저 저장소: 로그인 상태를 유지하려고 로그인 세션 정보를 브라우저에 저장합니다. 광고나
          방문 분석 도구는 쓰지 않습니다.
        </li>
        <li>
          시세와 DART 공시는 공개 정보를 가져오는 것이며 이용자별 정보가 아닙니다.
        </li>
      </ul>
    ),
  },
  {
    title: "2. 이용 목적",
    body: (
      <p>
        내 보유 종목과 산 이유를 보여 주고, 내가 정한 팔 조건이나 중요 공시가 생겼을 때 앱 안
        알림으로 알려 주기 위해서만 씁니다. 다른 목적으로 쓰거나 판매하지 않습니다.
      </p>
    ),
  },
  {
    title: "3. 누가 볼 수 있나",
    body: (
      <p>
        앱에서는 로그인한 본인의 기록만 조회됩니다. 다만 운영자는 데이터베이스 관리 권한이 있어
        기술적으로는 기록을 열람할 수 있습니다. 서비스 운영과 오류 해결에 필요한 경우를 제외하고
        열람하지 않습니다.
      </p>
    ),
  },
  {
    title: "4. 외부 서비스로 전달되는 정보",
    body: (
      <ul className="list-disc space-y-1 pl-5">
        <li>Supabase: 로그인과 데이터베이스(위 1번의 정보 전부).</li>
        <li>Vercel, Render: 웹 화면과 서버 처리(요청에 담긴 정보).</li>
        <li>GitHub Actions: 하루 두 번 시세와 공시를 수집하고 알림을 만드는 작업(데이터베이스 접속).</li>
        <li>
          AI 판정(Anthropic): 공시가 산 이유를 뒷받침하는지 AI로 살펴보는 기능입니다. 켜져 있으면
          내가 적은 산 이유(메모)와 공시 본문이 Anthropic API로 전송됩니다. 현재는 이 기능이 꺼져
          있고, 결과를 화면에 보여 주지도 않습니다. 켜기 전에 이 문서를 먼저 고칩니다.
        </li>
        <li>
          위 서비스의 서버는 국외에 있을 수 있습니다. 정확한 위치는 각 서비스의 설정에 따르며 이
          문서에서 확인한 바가 없습니다.
        </li>
      </ul>
    ),
  },
  {
    title: "5. 보관과 삭제",
    body: (
      <ul className="list-disc space-y-1 pl-5">
        <li>
          보유 종목 상세 화면에서 포지션을 삭제하면 그 포지션의 거래, 산 이유, 팔 조건, 복기, 알림이
          함께 삭제됩니다.
        </li>
        <li>
          계정 전체(로그인 정보 포함)를 지우려면 서비스를 안내해 준 운영자에게 직접 요청해 주세요.
          앱 안에서 직접 지우는 기능은 아직 없습니다.
        </li>
      </ul>
    ),
  },
  {
    title: "6. 투자 권유가 아닙니다",
    body: (
      <p>
        이 서비스는 산 이유와 공시·가격 사실을 보여 드릴 뿐 매수·매도를 권하지 않습니다. 모든 판단과
        책임은 이용자에게 있습니다.
      </p>
    ),
  },
  {
    title: "7. 변경과 문의",
    body: (
      <p>
        이 서비스는 개인이 만든 프로젝트라 별도 문의 창구가 없습니다. 문의, 열람, 삭제 요청은 서비스를
        안내해 준 운영자에게 직접 전달해 주세요. 내용이 바뀌면 이 페이지에 새 시행일과 함께 올립니다.
      </p>
    ),
  },
];

export default function PrivacyPage() {
  return (
    <main className="mx-auto w-full max-w-2xl flex-1 px-6 py-8">
      <h1 className="text-2xl font-semibold">개인정보 처리방침</h1>
      <p className="mt-1 text-sm text-zinc-500">시행일 {EFFECTIVE_DATE}</p>
      <div className="mt-6 space-y-6 text-sm leading-6 text-zinc-800">
        {sections.map((s) => (
          <section key={s.title}>
            <h2 className="mb-2 text-base font-semibold">{s.title}</h2>
            {s.body}
          </section>
        ))}
      </div>
      <p className="mt-8 text-sm">
        <Link href="/" className="underline">
          돌아가기
        </Link>
      </p>
    </main>
  );
}
