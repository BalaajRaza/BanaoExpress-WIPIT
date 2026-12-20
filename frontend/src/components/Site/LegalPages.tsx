import React from 'react';
import { usePageMeta } from '../../services/pageMeta';
import { CONTACT_EMAIL, SitePage, sitePath } from './SitePage';

const UPDATED = '12 December 2026';

const H2: React.FC<{ id: string; children: React.ReactNode }> = ({ id, children }) => (
  <h2 id={id} className="mt-12 scroll-mt-6 font-brico text-[24px] font-semibold tracking-[-0.01em]">{children}</h2>
);
const P: React.FC<{ children: React.ReactNode }> = ({ children }) => <p className="mt-4 text-[16px] leading-[1.7] text-slate-700">{children}</p>;
const UL: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <ul className="mt-4 list-disc space-y-2 pl-5 text-[16px] leading-[1.7] text-slate-700 marker:text-violet-500">{children}</ul>
);
const Mail = () => <a href={`mailto:${CONTACT_EMAIL}`} className="font-medium text-violet-700 underline underline-offset-2">{CONTACT_EMAIL}</a>;

const Heading: React.FC<{ title: string; intro: string }> = ({ title, intro }) => (
  <header>
    <h1 className="font-brico text-[clamp(36px,6vw,56px)] font-semibold leading-[1.02] tracking-[-0.03em]">{title}</h1>
    <p className="mt-3 text-[14px] text-slate-500">Last updated {UPDATED}</p>
    <p className="mt-6 text-[18px] leading-[1.6] text-slate-700">{intro}</p>
  </header>
);

export const PrivacyPage: React.FC = () => {
  usePageMeta({
    title: 'Privacy Policy',
    description: 'What WIPit collects, why, who processes it, how long it is kept, and how to have it deleted.',
    path: '/privacy',
  });
  return (
    <SitePage>
      <article>
        <Heading title="Privacy Policy" intro="WIPit keeps your task board in step with your Git history. To do that it needs some information about you and your projects. This page explains what we collect, why, and the choices you have." />

        <H2 id="collect">What we collect</H2>
        <UL>
          <li><strong>Account details:</strong> your name, email address, role and company (if you add one), and a hashed password if you set one. If you sign in with Google or GitHub, we receive your name, email, avatar and account id from them.</li>
          <li><strong>Project content:</strong> the documents you upload (such as PRDs), the requirements and tasks made from them, and your team's membership.</li>
          <li><strong>Git activity:</strong> for repositories you connect, commit messages, authors' names and emails, timestamps and the changed code needed to match commits to tasks.</li>
          <li><strong>Commit emails:</strong> emails you or GitHub confirm as yours, so your commits are credited to you.</li>
          <li><strong>Usage data:</strong> if you allow analytics, anonymous page-view counts from Cloudflare Web Analytics. It sets no cookies and does not identify you.</li>
        </UL>

        <H2 id="use">How we use it</H2>
        <UL>
          <li>To sign you in, keep your workspace and send the emails you ask for (sign-up codes and team invitations).</li>
          <li>To turn documents into requirements and tasks, and to match commits to tasks and explain every decision.</li>
          <li>To keep the service secure, for example the human check on sign-up and sign-in.</li>
        </UL>
        <P>We don't sell your data, show ads, or use your code or documents to train AI models.</P>

        <H2 id="ai">AI processing</H2>
        <P>Documents and commit details are analysed by the AI model your workspace uses. On the hosted service that is Google Gemini, called through Google's API. A project's manager can switch cloud AI off for documents or commits in the project's settings; WIPit then uses its local fallbacks for that project.</P>

        <H2 id="processors">Who processes data for us</H2>
        <UL>
          <li><strong>Render:</strong> runs the WIPit server.</li>
          <li><strong>Supabase:</strong> hosts the database, and handles the Google and GitHub sign-in step.</li>
          <li><strong>Cloudflare:</strong> serves the website, runs the human check (Turnstile) and, with your consent, Web Analytics.</li>
          <li><strong>Google:</strong> Gemini AI processing, and Google sign-in if you use it.</li>
          <li><strong>GitHub:</strong> GitHub sign-in and account connection, if you use them.</li>
          <li><strong>Resend:</strong> delivers our emails.</li>
        </UL>

        <H2 id="cookies">Cookies and local storage</H2>
        <P>WIPit doesn't use advertising or tracking cookies. When you sign in, two essential cookies keep you signed in: one on app.wipit.dev holds your sign-in token and can't be read by any other site, and one shared by wipit.dev and app.wipit.dev holds your name, email and profile picture so the site can show who is signed in. They end when you close your browser or sign out, and the token itself expires after 7 days. Your cookie choice and a few display preferences are kept in local storage. Cloudflare's human check may set a cookie it needs to work. You can change your analytics choice at any time from <strong>Cookie settings</strong> in the footer.</P>

        <H2 id="retention">How long we keep it</H2>
        <P>We keep your account and project data while your account is active. When you delete a project, its documents, tasks and commit records are deleted. When you ask us to delete your account, we delete your personal details within 30 days; commits stay in the projects they belong to without your name attached.</P>

        <H2 id="rights">Your choices and rights</H2>
        <P>You can see and change your profile and commit emails in the app at any time. To get a copy of your data, correct it, or delete your account, email <Mail />. Depending on where you live, you may also have the right to object to processing or to complain to your data-protection authority.</P>

        <H2 id="changes">Changes</H2>
        <P>If we change this policy in a way that matters, we'll update the date above and tell signed-in users in the app.</P>

        <H2 id="contact">Contact</H2>
        <P>Questions about privacy: <Mail />. See also our <a href={sitePath('/terms')} className="font-medium text-violet-700 underline underline-offset-2">Terms of Service</a>.</P>
      </article>
    </SitePage>
  );
};

export const TermsPage: React.FC = () => {
  usePageMeta({
    title: 'Terms of Service',
    description: 'The terms for using WIPit: your account, your content, acceptable use, plans and our responsibilities.',
    path: '/terms',
  });
  return (
    <SitePage>
      <article>
        <Heading title="Terms of Service" intro="These terms cover your use of WIPit, the hosted service at wipit.dev and app.wipit.dev. By creating an account or using WIPit you agree to them." />

        <H2 id="account">Your account</H2>
        <UL>
          <li>Give accurate details, keep your password safe, and tell us at <Mail /> if you think someone else has access.</li>
          <li>You're responsible for what happens in your account and in the projects you manage.</li>
          <li>You must be old enough to agree to these terms where you live.</li>
        </UL>

        <H2 id="content">Your content</H2>
        <P>You keep full ownership of your code, commits, documents and everything else you bring to WIPit. You give us permission to store and process it only to run the service for you, including sending it to the AI model your workspace uses (see the <a href={sitePath('/privacy')} className="font-medium text-violet-700 underline underline-offset-2">Privacy Policy</a>). You confirm you have the right to connect the repositories and upload the documents you use.</P>

        <H2 id="use">Acceptable use</H2>
        <P>Don't use WIPit to break the law, to access repositories or data you aren't allowed to, to send spam, or to probe, overload or disrupt the service. Don't try to get around the human check, usage limits or access controls.</P>

        <H2 id="ai">AI suggestions</H2>
        <P>WIPit uses AI to draft requirements, plan tasks and match commits. Every suggestion comes with its reasons, and by default a person approves changes before a task is marked done. AI can be wrong: review what it proposes before you rely on it.</P>

        <H2 id="plans">Plans and payment</H2>
        <P>The Free plan costs nothing. Paid plans, when you choose one, are billed as shown at the time you subscribe. We'll give notice before changing a paid plan's price.</P>

        <H2 id="availability">Availability and changes</H2>
        <P>We work to keep WIPit available and your data safe, but the service is provided "as is", without guarantees that it will be uninterrupted or error-free. We may change or improve features; if we remove something important, we'll tell you in advance where we can.</P>

        <H2 id="ending">Ending your use</H2>
        <P>You can stop using WIPit and ask us to delete your account at any time. We may suspend or close accounts that break these terms or put the service or other users at risk, and will tell you why unless the law prevents it.</P>

        <H2 id="liability">Liability</H2>
        <P>To the extent the law allows, WIPit isn't liable for indirect or consequential losses, such as lost profits or data, arising from your use of the service. Nothing in these terms limits liability that can't be limited by law.</P>

        <H2 id="changes">Changes to these terms</H2>
        <P>We may update these terms. If a change matters, we'll update the date above and tell signed-in users before it takes effect. Continuing to use WIPit after that means you accept the new terms.</P>

        <H2 id="contact">Contact</H2>
        <P>Questions about these terms: <Mail />.</P>
      </article>
    </SitePage>
  );
};
