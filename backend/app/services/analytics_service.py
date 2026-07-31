"""Service for analytics tracking and reporting."""
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, and_, func, select, case, cast, Float, delete

from app.models.analytics import APIUsageAnalytics
from app.models.client import ClientMaster
from app.models.internal_user import InternalUser
from app.models.database_master import DatabaseMaster
from app.utils.errors import ResourceNotFoundError

logger = logging.getLogger(__name__)


class AnalyticsService:
    """Service for analytics operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def track_api_usage(
        self,
        endpoint: str,
        method: str,
        query_type: str,
        status_code: int,
        response_time_ms: float,
        client_id: Optional[str] = None,
        user_id: Optional[str] = None,
        rows_affected: int = 0,
        data_size_bytes: int = 0,
        error_message: Optional[str] = None,
        user_agent: Optional[str] = None,
        ip_address: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> APIUsageAnalytics:
        """
        Track an API usage event.

        Args:
            client_id: Client UUID
            endpoint: API endpoint path
            method: HTTP method
            query_type: Type of query (sql, chat, document_qa, etc.)
            status_code: HTTP status code
            response_time_ms: Response time in milliseconds
            rows_affected: Number of rows affected (default 0)
            data_size_bytes: Size of data in bytes (default 0)
            error_message: Error message if request failed (optional)
            user_agent: User-Agent header (optional)
            ip_address: Client IP address (optional)
            request_id: Request ID for tracking (optional)

        Returns:
            Created APIUsageAnalytics record
        """
        try:
            # If previous operations in the same request failed, reset transaction state
            # before attempting analytics insert.
            if self.db.in_transaction():
                await self.db.rollback()

            analytics = APIUsageAnalytics(
                client_id=UUID(client_id) if client_id else None,
                user_id=UUID(user_id) if user_id else None,
                endpoint=endpoint,
                method=method,
                query_type=query_type,
                status_code=status_code,
                response_time_ms=response_time_ms,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=user_agent,
                ip_address=ip_address,
                request_id=request_id,
            )
            self.db.add(analytics)
            await self.db.commit()
            await self.db.refresh(analytics)
            logger.info(f"Tracked API usage: {endpoint} for client {client_id}")
            return analytics
        except Exception as e:
            logger.error(f"Error tracking API usage: {str(e)}")
            try:
                await self.db.rollback()
            except Exception:
                pass
            # Analytics failures should never break the main API flow.
            return None

    async def get_client_analytics(
        self,
        client_id: str,
        days: int = 30,
        limit: int = 100,
    ) -> List[APIUsageAnalytics]:
        """
        Get analytics records for a specific client.

        Args:
            client_id: Client UUID
            days: Number of days to look back
            limit: Maximum records to return

        Returns:
            List of APIUsageAnalytics records
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)

            query = select(APIUsageAnalytics).where(
                and_(
                    APIUsageAnalytics.client_id == UUID(client_id),
                    APIUsageAnalytics.created_at >= start_date
                )
            ).order_by(desc(APIUsageAnalytics.created_at)).limit(limit)

            result = await self.db.execute(query)
            return result.scalars().all()
        except Exception as e:
            logger.error(f"Error fetching client analytics: {str(e)}")
            return []

    async def get_client_dashboard_stats(self, client_id: str, days: int = 30) -> Dict[str, Any]:
        """
        Get dashboard statistics for a client.

        Args:
            client_id: Client UUID
            days: Number of days to analyze

        Returns:
            Dictionary with analytics stats
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)
            client_uuid = UUID(client_id)

            # Query analytics for the client
            query_filter = and_(
                APIUsageAnalytics.client_id == client_uuid,
                APIUsageAnalytics.created_at >= start_date
            )

            query = select(APIUsageAnalytics).where(query_filter)
            result = await self.db.execute(query)
            analytics_data = result.scalars().all()

            if not analytics_data:
                return {
                    "total_requests": 0,
                    "successful_requests": 0,
                    "failed_requests": 0,
                    "error_rate": 0.0,
                    "avg_response_time_ms": 0,
                    "total_data_processed_bytes": 0,
                    "requests_by_type": {},
                    "requests_by_endpoint": {},
                    "status_codes": {},
                }

            # Calculate stats
            total_requests = len(analytics_data)
            successful_requests = sum(1 for a in analytics_data if 200 <= a.status_code < 300)
            failed_requests = total_requests - successful_requests
            error_rate = (failed_requests / total_requests * 100) if total_requests > 0 else 0

            avg_response_time = sum(a.response_time_ms for a in analytics_data) / total_requests if total_requests > 0 else 0
            total_data_processed = sum(a.data_size_bytes for a in analytics_data)

            # Group by query type
            requests_by_type = {}
            for a in analytics_data:
                requests_by_type[a.query_type] = requests_by_type.get(a.query_type, 0) + 1

            # Group by endpoint
            requests_by_endpoint = {}
            for a in analytics_data:
                requests_by_endpoint[a.endpoint] = requests_by_endpoint.get(a.endpoint, 0) + 1

            # Group by status code
            status_codes = {}
            for a in analytics_data:
                status_codes[str(a.status_code)] = status_codes.get(str(a.status_code), 0) + 1

            return {
                "total_requests": total_requests,
                "successful_requests": successful_requests,
                "failed_requests": failed_requests,
                "error_rate": round(error_rate, 2),
                "avg_response_time_ms": round(avg_response_time, 2),
                "total_data_processed_bytes": total_data_processed,
                "requests_by_type": requests_by_type,
                "requests_by_endpoint": requests_by_endpoint,
                "status_codes": status_codes,
                "period_days": days,
            }
        except Exception as e:
            logger.error(f"Error calculating dashboard stats: {str(e)}")
            return {}

    async def get_all_clients_stats(self, days: int = 30) -> Dict[str, Any]:
        """
        Get analytics statistics for all active clients using a single
        aggregated query (fixes N+1 query problem).

        Args:
            days: Number of days to analyze

        Returns:
            Dictionary with aggregated stats
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)

            # Single aggregated query — no per-client loop
            query = (
                select(
                    APIUsageAnalytics.client_id,
                    ClientMaster.client_name,
                    func.count().label("total_requests"),
                    func.sum(
                        case(
                            (and_(APIUsageAnalytics.status_code >= 200, APIUsageAnalytics.status_code < 300), 1),
                            else_=0,
                        )
                    ).label("successful_requests"),
                    func.sum(
                        case(
                            (APIUsageAnalytics.status_code >= 400, 1),
                            else_=0,
                        )
                    ).label("failed_requests"),
                    func.avg(APIUsageAnalytics.response_time_ms).label("avg_response_time_ms"),
                )
                .join(ClientMaster, APIUsageAnalytics.client_id == ClientMaster.id)
                .where(
                    and_(
                        APIUsageAnalytics.created_at >= start_date,
                        APIUsageAnalytics.client_id.isnot(None),
                        ClientMaster.is_active == True,
                    )
                )
                .group_by(APIUsageAnalytics.client_id, ClientMaster.client_name)
                .order_by(func.count().desc())
            )

            result = await self.db.execute(query)
            rows = result.all()

            client_stats = []
            total_requests = 0

            for row in rows:
                requests = int(row.total_requests)
                successful = int(row.successful_requests)
                failed = int(row.failed_requests)
                total_requests += requests

                client_stats.append({
                    "client_id": str(row.client_id),
                    "client_name": row.client_name,
                    "requests": requests,
                    "successful_requests": successful,
                    "failed_requests": failed,
                    "error_rate": round((failed / requests * 100) if requests > 0 else 0, 2),
                    "avg_response_time_ms": round(float(row.avg_response_time_ms or 0), 2),
                })

            # Get total active clients count
            client_count_result = await self.db.execute(
                select(func.count()).select_from(ClientMaster).where(ClientMaster.is_active == True)
            )
            total_clients = client_count_result.scalar() or 0

            # Calculate daily query counts for query volume trend
            trend_query = (
                select(
                    func.date(APIUsageAnalytics.created_at).label("day"),
                    func.count().label("count")
                )
                .where(APIUsageAnalytics.created_at >= start_date)
                .group_by(func.date(APIUsageAnalytics.created_at))
                .order_by(func.date(APIUsageAnalytics.created_at))
            )
            trend_result = await self.db.execute(trend_query)
            trend_rows = trend_result.all()

            daily_trend = {}
            # Initialize all days with 0
            for i in range(days):
                d = (start_date + timedelta(days=i+1)).date()
                daily_trend[d.isoformat()] = 0

            for row in trend_rows:
                day_str = row.day.isoformat() if hasattr(row.day, 'isoformat') else str(row.day)
                if day_str in daily_trend:
                    daily_trend[day_str] = int(row.count)

            trend_list = [{"day": k, "count": v} for k, v in sorted(daily_trend.items())]

            # Get DatabaseMaster records mapping
            db_map = {}
            db_result = await self.db.execute(select(DatabaseMaster))
            for db_rec in db_result.scalars().all():
                db_map[db_rec.id] = {
                    "name": db_rec.db_name,
                    "tech": "PostgreSQL"
                }
                if db_rec.internal_config:
                    db_map[db_rec.id]["tech"] = db_rec.internal_config.database_type

            # Map clients to databases and technology
            client_db_map = {}
            client_result = await self.db.execute(select(ClientMaster.id, ClientMaster.database_master_id, ClientMaster.database_type))
            for row in client_result.all():
                client_db_map[row.id] = {
                    "db_master_id": row.database_master_id,
                    "tech": row.database_type or "PostgreSQL"
                }

            # Map users to databases
            user_db_map = {}
            user_result = await self.db.execute(select(InternalUser.id, InternalUser.database_master_id))
            for row in user_result.all():
                user_db_map[row.id] = row.database_master_id

            # Get API usage counts by client and user
            usage_query = (
                select(
                    APIUsageAnalytics.client_id,
                    APIUsageAnalytics.user_id,
                    func.count().label("req_count")
                )
                .where(APIUsageAnalytics.created_at >= start_date)
                .group_by(APIUsageAnalytics.client_id, APIUsageAnalytics.user_id)
            )
            usage_res = await self.db.execute(usage_query)
            usage_rows = usage_res.all()

            db_counts = {}
            tech_counts = {}

            for row in usage_rows:
                count = int(row.req_count)
                db_master_id = None
                tech = "PostgreSQL"
                
                if row.client_id and row.client_id in client_db_map:
                    db_master_id = client_db_map[row.client_id]["db_master_id"]
                    tech = client_db_map[row.client_id]["tech"]
                elif row.user_id and row.user_id in user_db_map:
                    db_master_id = user_db_map[row.user_id]
                    if db_master_id and db_master_id in db_map:
                        tech = db_map[db_master_id]["tech"]

                if db_master_id and db_master_id in db_map:
                    db_name = db_map[db_master_id]["name"]
                    db_counts[db_name] = db_counts.get(db_name, 0) + count
                    tech_counts[tech] = tech_counts.get(tech, 0) + count
                else:
                    name = "SQLite (Local Dev)" if tech == "SQLite" else "Default Database"
                    db_counts[name] = db_counts.get(name, 0) + count
                    tech_counts[tech] = tech_counts.get(tech, 0) + count

            total_db_requests = sum(db_counts.values()) or 1
            database_stats = []
            for name, count in sorted(db_counts.items(), key=lambda x: x[1], reverse=True):
                icon = "🐘"
                name_lower = name.lower()
                if "postgres" in name_lower:
                    icon = "🐘"
                elif "mysql" in name_lower:
                    icon = "🐬"
                elif "sqlite" in name_lower:
                    icon = "🗄"
                elif "oracle" in name_lower:
                    icon = "🟥"
                elif "mssql" in name_lower or "sql server" in name_lower:
                    icon = "🗄"
                
                database_stats.append({
                    "name": name,
                    "icon": icon,
                    "count": count,
                    "percentage": round((count / total_db_requests) * 100, 1)
                })

            # Calculate simulated token usage based on data size and request counts
            total_size_query = select(func.sum(APIUsageAnalytics.data_size_bytes)).where(APIUsageAnalytics.created_at >= start_date)
            total_size_res = await self.db.execute(total_size_query)
            total_size_bytes = total_size_res.scalar() or 0

            prompt_tokens = total_requests * 1200 + int(total_size_bytes / 10)
            completion_tokens = total_requests * 450 + int(total_size_bytes / 25)
            total_tokens = prompt_tokens + completion_tokens
            token_limit = 1000000
            token_percent = min(100.0, round((total_tokens / token_limit) * 100, 1))

            token_usage = {
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": total_tokens,
                "limit": token_limit,
                "percentage": token_percent
            }

            return {
                "total_clients": total_clients,
                "total_requests": total_requests,
                "client_stats": client_stats,
                "period_days": days,
                "daily_trend": trend_list,
                "database_stats": database_stats,
                "token_usage": token_usage,
            }
        except Exception as e:
            logger.error(f"Error calculating all clients stats: {str(e)}")
            return {}

    async def get_user_dashboard_stats(self, user_id: str, days: int = 30) -> Dict[str, Any]:
        """
        Get dashboard statistics for an internal user.

        Args:
            user_id: User UUID
            days: Number of days to analyze

        Returns:
            Dictionary with analytics stats
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)
            user_uuid = UUID(user_id)

            # Query analytics for the user
            query_filter = and_(
                APIUsageAnalytics.user_id == user_uuid,
                APIUsageAnalytics.created_at >= start_date
            )

            query = select(APIUsageAnalytics).where(query_filter)
            result = await self.db.execute(query)
            analytics_data = result.scalars().all()

            if not analytics_data:
                return {
                    "total_requests": 0,
                    "successful_requests": 0,
                    "failed_requests": 0,
                    "error_rate": 0.0,
                    "avg_response_time_ms": 0,
                    "total_data_processed_bytes": 0,
                    "requests_by_type": {},
                    "requests_by_endpoint": {},
                    "status_codes": {},
                }

            # Calculate stats
            total_requests = len(analytics_data)
            successful_requests = sum(1 for a in analytics_data if 200 <= a.status_code < 300)
            failed_requests = total_requests - successful_requests
            error_rate = (failed_requests / total_requests * 100) if total_requests > 0 else 0

            avg_response_time = sum(a.response_time_ms for a in analytics_data) / total_requests if total_requests > 0 else 0
            total_data_processed = sum(a.data_size_bytes for a in analytics_data)

            # Group by query type
            requests_by_type = {}
            for a in analytics_data:
                requests_by_type[a.query_type] = requests_by_type.get(a.query_type, 0) + 1

            # Group by endpoint
            requests_by_endpoint = {}
            for a in analytics_data:
                requests_by_endpoint[a.endpoint] = requests_by_endpoint.get(a.endpoint, 0) + 1

            # Group by status code
            status_codes = {}
            for a in analytics_data:
                status_codes[str(a.status_code)] = status_codes.get(str(a.status_code), 0) + 1

            return {
                "total_requests": total_requests,
                "successful_requests": successful_requests,
                "failed_requests": failed_requests,
                "error_rate": round(error_rate, 2),
                "avg_response_time_ms": round(avg_response_time, 2),
                "total_data_processed_bytes": total_data_processed,
                "requests_by_type": requests_by_type,
                "requests_by_endpoint": requests_by_endpoint,
                "status_codes": status_codes,
                "period_days": days,
            }
        except Exception as e:
            logger.error(f"Error calculating user dashboard stats: {str(e)}")
            return {}

    async def get_all_users_stats(self, days: int = 30) -> Dict[str, Any]:
        """
        Get analytics statistics for all active internal users using a
        single aggregated query (fixes N+1 query problem).

        Args:
            days: Number of days to analyze

        Returns:
            Dictionary with aggregated stats
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)

            # Single aggregated query — no per-user loop
            query = (
                select(
                    APIUsageAnalytics.user_id,
                    InternalUser.first_name,
                    InternalUser.last_name,
                    InternalUser.email,
                    func.count().label("total_requests"),
                    func.sum(
                        case(
                            (and_(APIUsageAnalytics.status_code >= 200, APIUsageAnalytics.status_code < 300), 1),
                            else_=0,
                        )
                    ).label("successful_requests"),
                    func.sum(
                        case(
                            (APIUsageAnalytics.status_code >= 400, 1),
                            else_=0,
                        )
                    ).label("failed_requests"),
                    func.avg(APIUsageAnalytics.response_time_ms).label("avg_response_time_ms"),
                )
                .join(InternalUser, APIUsageAnalytics.user_id == InternalUser.id)
                .where(
                    and_(
                        APIUsageAnalytics.created_at >= start_date,
                        APIUsageAnalytics.user_id.isnot(None),
                        InternalUser.is_active == True,
                    )
                )
                .group_by(
                    APIUsageAnalytics.user_id,
                    InternalUser.first_name,
                    InternalUser.last_name,
                    InternalUser.email,
                )
                .order_by(func.count().desc())
            )

            result = await self.db.execute(query)
            rows = result.all()

            user_stats = []
            total_requests = 0

            for row in rows:
                requests = int(row.total_requests)
                successful = int(row.successful_requests)
                failed = int(row.failed_requests)
                total_requests += requests

                user_stats.append({
                    "user_id": str(row.user_id),
                    "user_name": f"{row.first_name} {row.last_name}",
                    "email": row.email,
                    "requests": requests,
                    "successful_requests": successful,
                    "failed_requests": failed,
                    "error_rate": round((failed / requests * 100) if requests > 0 else 0, 2),
                    "avg_response_time_ms": round(float(row.avg_response_time_ms or 0), 2),
                })

            # Get total active users count
            user_count_result = await self.db.execute(
                select(func.count()).select_from(InternalUser).where(InternalUser.is_active == True)
            )
            total_users = user_count_result.scalar() or 0

            return {
                "total_users": total_users,
                "total_requests": total_requests,
                "user_stats": user_stats,
                "period_days": days,
            }
        except Exception as e:
            logger.error(f"Error calculating all users stats: {str(e)}")
            return {}

    async def get_error_logs(
        self,
        client_id: Optional[str] = None,
        days: int = 7,
        limit: int = 50,
    ) -> List[APIUsageAnalytics]:
        """
        Get error logs.

        Args:
            client_id: Optional specific client ID
            days: Number of days to look back
            limit: Maximum records to return

        Returns:
            List of error analytics records
        """
        try:
            start_date = datetime.now(timezone.utc) - timedelta(days=days)

            filters = [
                APIUsageAnalytics.error_message != None,
                APIUsageAnalytics.created_at >= start_date
            ]

            if client_id:
                filters.append(APIUsageAnalytics.client_id == UUID(client_id))

            query = select(APIUsageAnalytics).where(
                and_(*filters)
            ).order_by(desc(APIUsageAnalytics.created_at)).limit(limit)
            result = await self.db.execute(query)
            return result.scalars().all()
        except Exception as e:
            logger.error(f"Error fetching error logs: {str(e)}")
            return []

    async def cleanup_old_analytics(self, days: int = 90) -> int:
        """
        Cleanup analytics records older than days.

        Args:
            days: Age of records to clean up (default 90)

        Returns:
            Number of deleted records
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            query = delete(APIUsageAnalytics).where(APIUsageAnalytics.created_at < cutoff)
            result = await self.db.execute(query)
            await self.db.commit()
            return result.rowcount
        except Exception as e:
            logger.error(f"Error cleaning up old analytics: {str(e)}")
            try:
                await self.db.rollback()
            except Exception:
                pass
            return 0


async def track_api_usage_background(
    endpoint: str,
    method: str,
    query_type: str,
    status_code: int,
    response_time_ms: float,
    client_id: Optional[str] = None,
    user_id: Optional[str] = None,
    rows_affected: int = 0,
    data_size_bytes: int = 0,
    error_message: Optional[str] = None,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
    request_id: Optional[str] = None,
):
    """Background task to track API usage using a dedicated AsyncSessionLocal instance."""
    from app.db.session import AsyncSessionLocal
    try:
        async with AsyncSessionLocal() as db:
            service = AnalyticsService(db)
            await service.track_api_usage(
                endpoint=endpoint,
                method=method,
                query_type=query_type,
                status_code=status_code,
                response_time_ms=response_time_ms,
                client_id=client_id,
                user_id=user_id,
                rows_affected=rows_affected,
                data_size_bytes=data_size_bytes,
                error_message=error_message,
                user_agent=user_agent,
                ip_address=ip_address,
                request_id=request_id,
            )
    except Exception as e:
        logger.error(f"Failed to track API usage in background: {str(e)}")
