CREATE TABLE "account" ("account_id" bigint, "district_id" bigint, "frequency" text, "date" timestamp without time zone);
CREATE TABLE "card" ("card_id" bigint, "disp_id" bigint, "type" text, "issued" timestamp without time zone);
CREATE TABLE "client" ("client_id" bigint, "gender" text, "birth_date" timestamp without time zone, "district_id" bigint);
CREATE TABLE "disp" ("disp_id" bigint, "client_id" bigint, "account_id" bigint, "type" text);
CREATE TABLE "district" ("district_id" bigint, "a2" text, "a3" text, "a4" text, "a5" text, "a6" text, "a7" text, "a8" bigint, "a9" bigint, "a10" double precision, "a11" bigint, "a12" double precision, "a13" double precision, "a14" bigint, "a15" bigint, "a16" bigint);
CREATE TABLE "loan" ("loan_id" bigint, "account_id" bigint, "date" timestamp without time zone, "amount" bigint, "duration" bigint, "payments" double precision, "status" text);
CREATE TABLE "order" ("order_id" bigint, "account_id" bigint, "bank_to" text, "account_to" bigint, "amount" double precision, "k_symbol" text);
CREATE TABLE "trans" ("trans_id" bigint, "account_id" bigint, "date" timestamp without time zone, "type" text, "operation" text, "amount" bigint, "balance" bigint, "k_symbol" text, "bank" text, "account" bigint);
