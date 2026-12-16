"use client";

import { useEffect, useState, type ReactNode } from "react";
import { api, type User } from "./client";
import { Forms, type Library } from "./resources/Forms";
import { Offers, type Catalog } from "./resources/Offers";
import { Underwriting, Recruit, type Manual, type Packages } from "./resources/Guides";
import s from "./resources.module.css";

type Props = { page: "offers" | "forms" | "underwriting" | "recruit"; user: User };

function Load<T>({ path, children }: {
  path: string; children: (data: T, reload: (message?: string) => void) => ReactNode;
}) {
  const [data, setData] = useState<T>();
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let live = true;
    api<T>(`/resources/${path}`).then(value => {
      if (live) setData(value);
    }).catch(err => { if (live) setError(err.message); });
    return () => { live = false; };
  }, [path, attempt]);

  function reload(message = "") {
    setError(""); setData(undefined); setNotice(message); setAttempt(n => n + 1);
  }
  return <>
    {notice && <p role="status" className={s.success}>{notice}</p>}
    {error ? <p role="alert">{error} <button className="link" onClick={() => reload()}>重新載入</button></p>
      : data ? children(data, reload) : <p role="status">載入中…</p>}
  </>;
}

export default function Resources({ page, user }: Props) {
  const [filter, setFilter] = useState("offers");
  const leader = user.role === "Leader";
  return <div className={`${s.root} stack`} key={page}>
    {page === "offers" && <Load<Catalog> key={filter} path={filter}>{(data, reload) =>
      <Offers data={data} leader={leader} change={setFilter} reload={reload} />}
    </Load>}
    {page === "forms" && <Load<Library> path="forms">{(data, reload) =>
      <Forms data={data} leader={leader} reload={reload} />}
    </Load>}
    {page === "underwriting" && <Load<Manual> path="underwriting">{data => <Underwriting data={data} />}</Load>}
    {page === "recruit" && <Load<Packages> path="recruit">{data => <Recruit data={data} />}</Load>}
  </div>;
}
