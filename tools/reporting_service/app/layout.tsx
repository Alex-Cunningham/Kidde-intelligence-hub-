import type {Metadata} from 'next';import './globals.css';
export const metadata:Metadata={title:'Kidde Intelligence Reporting',description:'Private reports from the accepted Kidde dashboard release.'};
export default function Layout({children}:{children:React.ReactNode}){return <html lang="en"><body>{children}</body></html>}
