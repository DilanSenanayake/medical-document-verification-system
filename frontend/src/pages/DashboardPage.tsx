import { Link } from "react-router-dom";
import { useMe, useLogout } from "../hooks/useAuth";

export default function DashboardPage() {
  const { data: user } = useMe();
  const logout = useLogout();

  return (
    <div className="min-h-screen bg-slate-50">
      <nav className="bg-white border-b border-slate-200 px-6 py-4 flex items-center justify-between">
        <span className="text-xl font-bold text-blue-700">MedVerify</span>
        <div className="flex items-center gap-4">
          <span className="text-sm text-slate-600">{user?.email}</span>
          <button
            onClick={logout}
            className="text-sm text-red-500 hover:text-red-700 font-medium transition-colors"
          >
            Sign out
          </button>
        </div>
      </nav>

      <main className="max-w-4xl mx-auto py-16 px-6 text-center">
        <div className="bg-white rounded-2xl shadow-sm border border-slate-200 p-12">
          <div className="w-16 h-16 bg-blue-100 rounded-full flex items-center justify-center mx-auto mb-6">
            <svg className="w-8 h-8 text-blue-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
              />
            </svg>
          </div>
          <h2 className="text-2xl font-semibold text-slate-800 mb-3">
            Welcome, {user?.email?.split("@")[0]}
          </h2>
          <p className="text-slate-500 text-sm max-w-sm mx-auto mb-8">
            Upload a primary document and reference monograph to run the verification pipeline.
          </p>
          <Link
            to="/upload"
            className="inline-block bg-blue-600 hover:bg-blue-700 text-white font-semibold rounded-lg px-6 py-2.5 text-sm transition-colors"
          >
            Upload documents
          </Link>
        </div>
      </main>
    </div>
  );
}
