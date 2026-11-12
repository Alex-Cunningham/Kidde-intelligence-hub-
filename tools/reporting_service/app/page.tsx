import {requireChatGPTUser} from './chatgpt-auth';import ReportBuilder from '../components/report-builder';
export const dynamic='force-dynamic';
export default async function Page(){const user=await requireChatGPTUser('/');return <ReportBuilder name={user.displayName}/>}
